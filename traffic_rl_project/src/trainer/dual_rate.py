"""Dual-rate (slow 1 s + fast 0.1 s chase) orchestration and composite checkpoint.

B1-B5 implementation for ADR-132.  Default-off fleet runs never import/use
this path; explicit ``follower_chase_fast_policy=True`` is required.
"""
import json
import logging
from pathlib import Path

import numpy as np
import torch

from src.algorithms.base_agent import (
    BaseRLAgent, _WEIGHTS_ONLY_STRIP, validate_np_rng_state,
    validate_state_dict_finite, validate_torch_rng_state,
)
from src.algorithms.fast_chase_agent import (
    FAST_CHASE_OBS_DIM, FAST_CHASE_SCHEMA_VERSION, FastChaseAgent,
    validate_fast_chase_input_std_metadata,
    validate_fast_chase_input_std_state,
)
from src.algorithms.mappo_agent import MAPPOAgent
from src.environments.train_fleet_env import FAST_CHASE_OBS_FIELDS
from src.trainer.specs.fast_chase_spec import expert_label_from_detail

logger = logging.getLogger('DualRate')

# Safety observation line (ADR-071): observation only, not a new criterion.
TRAINING_LIMIT_PEAK_KN = 1500.0


def _py_scalar(value):
    """Convert tensor/numpy/array scalar to a JSON-safe Python scalar."""
    if value is None:
        return None
    if isinstance(value, np.ndarray):
        if value.size == 0:
            return None
        value = value.reshape(-1)[0]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        val = float(value)
        return val if np.isfinite(val) else None
    return value


def _jsonable(value):
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, np.generic):
        return _jsonable(value.item())
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, float):
        return value if np.isfinite(value) else None
    return value


class RuleFastProvider:
    """Explicit rule-supplied control arm (expert labels, no learnable fast params)."""

    supply = 'rule'
    store_fast = False

    def __init__(self, env):
        self.v_min = float(env.v_min)
        self.v_max = float(env.v_max)

    def __call__(self, env, ti, obs, detail, raw_step):
        lab = expert_label_from_detail(detail, self.v_min, self.v_max)
        return {
            'b': int(lab['b']),
            'v_req_mps': float(lab['v_req_mps']),
            'aux': {'supply': 'rule', 'raw_v_req_mps': lab['raw_v_req_mps']},
        }

    def commit(self, env, reward, done, expected):
        return []


class LearnedFastProvider:
    """Learned-policy provider; samples per follower at column-order control time."""

    supply = 'learned'

    def __init__(self, agent, env=None, deterministic=False, store=True):
        if agent is None:
            raise ValueError('learned fast supply requires a FastChaseAgent')
        self.agent = agent
        self.deterministic = bool(deterministic)
        self.store = bool(store)
        self.pending = []

    def __call__(self, env, ti, obs, detail, raw_step):
        out = self.agent.select_follower(obs, ti, deterministic=self.deterministic)
        b = int(np.asarray(out['b']).item())
        v_req = float(np.asarray(out['v_req_mps']).item())
        z = float(np.asarray(out['z']).item())
        lp = float(np.asarray(out['log_prob']).item())
        val = float(np.asarray(out['value']).item())
        if self.store:
            self.pending.append({
                'ti': int(ti), 'raw_step': int(raw_step),
                'obs': np.asarray(obs, dtype=np.float32).copy(),
                'b': b, 'z': z, 'log_prob': lp, 'value': val,
                'v_req_mps': v_req, 'detail': detail,
            })
        return {
            'b': b, 'v_req_mps': v_req,
            'aux': {
                'supply': 'learned', 'log_prob': lp, 'z': z, 'x': float(out['x']),
                'log_std': _py_scalar(out.get('log_std')),
                'noise_std': _py_scalar(out.get('noise_std')),
                'entropy': _py_scalar(out.get('entropy')),
                'switch_prob': _py_scalar(out.get('switch_prob')),
                'mu': _py_scalar(out.get('mu')),
            },
        }

    def commit(self, env, reward, done, expected):
        if not self.store:
            self.pending = []
            return []
        recs = self.pending
        self.pending = []
        if len(recs) != int(expected):
            raise RuntimeError(
                f'fast callback events {len(recs)} != expected followers {expected}')
        if [r['ti'] for r in recs] != list(range(1, expected + 1)):
            raise RuntimeError('fast callback events out of follower order')
        obs = np.stack([r['obs'] for r in recs], axis=0)
        b = np.asarray([r['b'] for r in recs], dtype=np.int64)
        z = np.asarray([r['z'] for r in recs], dtype=np.float32)
        lp = np.asarray([r['log_prob'] for r in recs], dtype=np.float32)
        val = np.asarray([r['value'] for r in recs], dtype=np.float32)
        self.agent.store_transition(obs, b, z, float(reward), lp, bool(done), val)
        return recs


def _slow_only_view(checkpoint: dict) -> dict:
    return {k: v for k, v in checkpoint.items()
            if k not in ('dual_rate_signature', 'fast_chase')}


def _validate_state_dict(module, state, label: str) -> None:
    if not isinstance(state, dict):
        raise ValueError(f'worker payload {label} state must be a dict')
    current = module.state_dict()
    if set(current.keys()) != set(state.keys()):
        raise ValueError(f'worker payload {label} state keys mismatch')
    for key, ref in current.items():
        val = state[key]
        if not torch.is_tensor(val):
            raise ValueError(f'worker payload {label}.{key} must be a tensor')
        if tuple(val.shape) != tuple(ref.shape):
            raise ValueError(f'worker payload {label}.{key} shape mismatch')
    validate_state_dict_finite(state, f'worker payload {label} state')


def attach_fast_provider(env, bundle, deterministic=False, store=True):
    """Attach the explicit fast provider to an env; never falls back to rule."""
    if not getattr(env, 'follower_chase_fast_policy', False):
        return None
    supply = getattr(env, 'follower_chase_fast_supply', 'learned')
    bundle_supply = getattr(bundle, 'supply', None)
    bundle_fast = getattr(bundle, 'fast', None)
    if supply == 'rule':
        if bundle_supply == 'learned' or bundle_fast is not None \
                or isinstance(bundle, FastChaseAgent):
            raise ValueError(
                'rule-supply environment cannot attach a learned fast bundle; '
                'provide an explicit rule arm without fast weights')
        provider = RuleFastProvider(env)
    elif supply == 'learned':
        if bundle_supply == 'rule':
            raise RuntimeError(
                'follower_chase_fast_supply=learned requires a loaded FastChaseAgent; '
                'rule-supply bundle rejected')
        fast = bundle_fast
        if fast is None and isinstance(bundle, FastChaseAgent):
            fast = bundle
        if fast is None:
            raise RuntimeError(
                'follower_chase_fast_supply=learned requires a loaded FastChaseAgent; '
                'no silent rule fallback is allowed')
        if not isinstance(fast, FastChaseAgent):
            raise ValueError('learned fast bundle does not carry a FastChaseAgent')
        expected_followers = int(getattr(env, 'num_trains', 0)) - 1
        if int(getattr(fast, 'num_followers', -1)) != expected_followers:
            raise ValueError(
                f'fast agent num_followers={getattr(fast, "num_followers", None)} '
                f'does not match environment followers={expected_followers}')
        if int(getattr(fast, 'obs_dim', -1)) != FAST_CHASE_OBS_DIM:
            raise ValueError('fast agent observation dimension mismatch')
        if tuple(getattr(fast, 'obs_fields', ())) != tuple(FAST_CHASE_OBS_FIELDS):
            raise ValueError('fast agent observation fields mismatch')
        if abs(float(getattr(fast, 'v_min', np.nan)) - float(env.v_min)) > 1e-3:
            raise ValueError('fast agent v_min does not match environment')
        if abs(float(getattr(fast, 'v_max', np.nan)) - float(env.v_max)) > 1e-3:
            raise ValueError('fast agent v_max does not match environment')
        provider = LearnedFastProvider(fast, env, deterministic=deterministic,
                                       store=store)
    else:
        raise ValueError(f'unknown follower_chase_fast_supply: {supply!r}')
    env.set_fast_chase_provider(provider)
    return provider


class DualRateFleetAgent(BaseRLAgent):
    """Composite slow MAPPOAgent + optional fast FastChaseAgent checkpoint owner."""

    def __init__(self, slow_agent: MAPPOAgent, fast_agent=None, supply: str = 'learned'):
        self.slow = slow_agent
        self.fast = fast_agent
        self.supply = str(supply)
        if self.supply not in ('learned', 'rule'):
            raise ValueError(
                f"unknown dual-rate supply {supply!r}; expected 'learned' or 'rule'")
        self.device = slow_agent.device
        if self.supply == 'learned' and self.fast is None:
            raise ValueError('learned dual-rate arm requires a FastChaseAgent')
        if self.supply == 'rule' and self.fast is not None:
            raise ValueError('rule-supply dual-rate arm must not carry trainable fast agent params')

    def __getattr__(self, name):
        # Proxy slow-agent read attributes for existing trainer/evaluator code.
        if name in ('slow', 'fast', 'supply') or name.startswith('__'):
            raise AttributeError(name)
        return getattr(self.slow, name)

    @property
    def trace_update(self):
        return getattr(self.slow, 'trace_update', None)

    @trace_update.setter
    def trace_update(self, value):
        self.slow.trace_update = value

    # Slow delegation ---------------------------------------------------
    def select_actions(self, global_state, deterministic=False):
        return self.slow.select_actions(global_state, deterministic)

    def get_log_prob(self, global_state, actions):
        return self.slow.get_log_prob(global_state, actions)

    def get_value(self, global_state):
        return self.slow.get_value(global_state)

    def store_transition(self, *args, **kwargs):
        return self.slow.store_transition(*args, **kwargs)

    def update(self):
        return self.slow.update()

    # Parallel weight sync ---------------------------------------------
    def _dual_rate_signature(self) -> dict:
        signature = {
            'kind': 'dual_rate_fleet', 'supply': self.supply,
            'fast_schema': FAST_CHASE_SCHEMA_VERSION,
            'fast_obs_dim': FAST_CHASE_OBS_DIM,
            'fast_obs_fields': list(FAST_CHASE_OBS_FIELDS),
            'fast_entropy_method': (self.fast.entropy_method
                                    if self.fast is not None else None),
        }
        if self.fast is not None:
            input_std = self.fast.require_input_standardization()
            signature['fast_input_std_schema'] = input_std['schema']
            signature['fast_input_std_digest'] = input_std['digest']
        return signature

    def weights_payload(self) -> dict:
        out = {
            'slow': {
                'policy': {k: v.detach().cpu() for k, v in self.slow.policy.state_dict().items()},
                'value': {k: v.detach().cpu() for k, v in self.slow.value.state_dict().items()},
                'vn_mean': float(self.slow.value_norm.mean),
                'vn_std': float(self.slow.value_norm.std),
            },
            'supply': self.supply,
            'dual_rate_signature': self._dual_rate_signature(),
            'model_signature': {
                'slow_num_drones': int(self.slow.num_drones),
                'slow_obs_dim': int(self.slow.obs_per_drone),
                'slow_act_dim': int(self.slow.act_per_drone),
                'fast_num_followers': (int(self.fast.num_followers)
                                       if self.fast is not None else None),
                'fast_v_min': (float(self.fast.v_min)
                               if self.fast is not None else None),
                'fast_v_max': (float(self.fast.v_max)
                               if self.fast is not None else None),
            },
        }
        if self.fast is not None:
            input_std = self.fast.require_input_standardization()
            out['model_signature']['fast_input_std_schema'] = input_std['schema']
            out['model_signature']['fast_input_std_digest'] = input_std['digest']
            out['fast'] = {
                'policy': {k: v.detach().cpu() for k, v in self.fast.policy.state_dict().items()},
                'value': {k: v.detach().cpu() for k, v in self.fast.value.state_dict().items()},
                'vn_mean': float(self.fast.value_norm.mean),
                'vn_std': float(self.fast.value_norm.std),
                'torch_rng_state': self.fast._rng.get_state(),
                'np_rng_state': self.fast._np_rng.get_state(),
                'input_standardization': input_std,
            }
        return out

    def _validate_worker_payload(self, payload: dict) -> None:
        if not isinstance(payload, dict):
            raise ValueError('worker payload must be a dict')
        if payload.get('supply') != self.supply:
            raise ValueError(
                f"worker payload supply={payload.get('supply')!r} conflicts with "
                f"agent supply={self.supply!r}")
        sig = payload.get('dual_rate_signature')
        if not isinstance(sig, dict):
            raise ValueError('worker payload missing dual_rate_signature')
        self._validate_dual_rate_signature(sig)
        msig = payload.get('model_signature')
        if not isinstance(msig, dict):
            raise ValueError('worker payload missing model_signature')
        expected_msig = {
            'slow_num_drones': int(self.slow.num_drones),
            'slow_obs_dim': int(self.slow.obs_per_drone),
            'slow_act_dim': int(self.slow.act_per_drone),
        }
        for key, val in expected_msig.items():
            if key not in msig or int(msig[key]) != val:
                raise ValueError(
                    f'worker payload model_signature {key}={msig.get(key)!r} '
                    f'does not match worker {val}')
        if self.supply == 'learned':
            if self.fast is None:
                raise ValueError('learned worker has no FastChaseAgent')
            for key, expected_value in (
                ('fast_num_followers', int(self.fast.num_followers)),
                ('fast_v_min', float(self.fast.v_min)),
                ('fast_v_max', float(self.fast.v_max)),
            ):
                if key not in msig or msig[key] is None:
                    raise ValueError(f'worker payload model_signature missing {key}')
                try:
                    got = float(msig[key])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f'worker payload model_signature {key} invalid') from exc
                if not np.isfinite(got):
                    raise ValueError(f'worker payload model_signature {key} non-finite')
                if key.startswith('fast_v_'):
                    if abs(got - expected_value) > 1e-3:
                        raise ValueError(
                            f'worker payload model_signature {key} mismatch')
                elif int(got) != expected_value:
                    raise ValueError(
                        f'worker payload model_signature {key} mismatch')
        if self.supply == 'learned':
            if self.fast is None:
                raise ValueError('learned worker has no FastChaseAgent')
            fp = payload.get('fast')
            if not isinstance(fp, dict):
                raise RuntimeError('worker payload missing fast policy weights')
            for key in ('policy', 'value', 'vn_mean', 'vn_std',
                        'torch_rng_state', 'np_rng_state',
                        'input_standardization'):
                if key not in fp:
                    raise ValueError(f'worker payload fast missing {key}')
            fast_std = validate_fast_chase_input_std_metadata(
                fp['input_standardization'],
                expected_obs_dim=int(self.fast.obs_dim))
            for key in ('fast_input_std_schema', 'fast_input_std_digest'):
                if key not in msig:
                    raise ValueError(f'worker payload model_signature missing {key}')
            if msig.get('fast_input_std_schema') != fast_std['schema'] or \
                    msig.get('fast_input_std_digest') != fast_std['digest']:
                raise ValueError(
                    'worker payload model_signature fast input standardization mismatch')
            for key in ('fast_input_std_schema', 'fast_input_std_digest'):
                if key not in sig:
                    raise ValueError(
                        f'worker payload dual_rate_signature missing {key}')
            if sig.get('fast_input_std_schema') != fast_std['schema'] or \
                    sig.get('fast_input_std_digest') != fast_std['digest']:
                raise ValueError(
                    'worker payload signature fast input standardization mismatch')
            if getattr(self.fast.policy, '_input_norm_ready', False):
                current_std = self.fast.require_input_standardization()
                if current_std['digest'] != fast_std['digest']:
                    raise ValueError(
                        'worker payload input standardization conflicts with worker')
            _validate_state_dict(self.fast.policy, fp['policy'], 'fast.policy')
            _validate_state_dict(self.fast.value, fp['value'], 'fast.value')
            validate_fast_chase_input_std_state(
                fp['policy'], fast_std, expected_obs_dim=int(self.fast.obs_dim))
            if not (np.isfinite(float(fp['vn_mean']))
                    and np.isfinite(float(fp['vn_std']))):
                raise ValueError('worker payload fast value_norm is non-finite')
            validate_torch_rng_state(fp['torch_rng_state'],
                                     'worker fast torch_rng_state')
            validate_np_rng_state(fp['np_rng_state'],
                                  'worker fast np_rng_state')
        elif self.supply == 'rule':
            if payload.get('fast') is not None:
                raise ValueError('rule worker payload must not carry fast weights')
        else:
            raise ValueError(f'unknown dual-rate supply {self.supply!r}')
        slow_p = payload.get('slow')
        if not isinstance(slow_p, dict):
            raise ValueError('worker payload missing slow weights')
        for key in ('policy', 'value', 'vn_mean', 'vn_std'):
            if key not in slow_p:
                raise ValueError(f'worker payload slow missing {key}')
        _validate_state_dict(self.slow.policy, slow_p['policy'], 'slow.policy')
        _validate_state_dict(self.slow.value, slow_p['value'], 'slow.value')
        if not (np.isfinite(float(slow_p['vn_mean']))
                and np.isfinite(float(slow_p['vn_std']))):
            raise ValueError('worker payload slow value_norm is non-finite')

    def load_weights_payload(self, payload: dict) -> None:
        self._validate_worker_payload(payload)
        slow_p = payload['slow']
        self.slow.policy.load_state_dict(slow_p['policy'])
        self.slow.value.load_state_dict(slow_p['value'])
        self.slow.value_norm.mean = slow_p['vn_mean']
        self.slow.value_norm.std = slow_p['vn_std']
        if self.fast is not None:
            fp = payload['fast']
            self.fast.policy.load_state_dict(fp['policy'])
            self.fast.value.load_state_dict(fp['value'])
            self.fast.policy.set_input_standardization(fp['input_standardization'])
            self.fast.value_norm.mean = fp['vn_mean']
            self.fast.value_norm.std = fp['vn_std']
            if 'torch_rng_state' in fp:
                self.fast._rng.set_state(validate_torch_rng_state(
                    fp['torch_rng_state'], 'worker fast torch_rng_state'))
            if 'np_rng_state' in fp:
                self.fast._np_rng.set_state(validate_np_rng_state(
                    fp['np_rng_state'], 'worker fast np_rng_state'))

    def reseed_fast_sampling(self, seed: int) -> None:
        if self.fast is not None:
            self.fast.reseed_sampling(seed)

    def import_fast_buffer(self, data) -> None:
        if self.fast is None or not data:
            return
        for item in data:
            self.fast.store_transition(*item)

    def export_fast_buffer(self):
        if self.fast is None or self.fast.buffer_states is None:
            return None
        items = []
        for i in range(len(self.fast.buffer_states)):
            b, z = self.fast.buffer_actions[i]
            items.append((self.fast.buffer_states[i], b, z,
                          self.fast.buffer_rewards[i],
                          self.fast.buffer_log_probs[i],
                          self.fast.buffer_dones[i],
                          self.fast.buffer_values[i],
                          self.fast.buffer_masks[i]))
        self.fast._clear_buffer()
        return items

    # Composite checkpoint ---------------------------------------------
    def _checkpoint_payload(self) -> dict:
        payload = self.slow._checkpoint_payload()
        payload['dual_rate_signature'] = self._dual_rate_signature()
        payload['fast_chase'] = (self.fast._checkpoint_payload()
                                 if self.fast is not None else None)
        return payload

    def _validate_dual_rate_signature(self, sig: dict) -> None:
        if not isinstance(sig, dict):
            raise ValueError('dual-rate signature must be a dict')
        for key in ('kind', 'supply', 'fast_schema', 'fast_obs_dim',
                    'fast_obs_fields', 'fast_entropy_method'):
            if key not in sig:
                raise ValueError(f'dual-rate signature missing field {key}')
        if sig.get('kind') != 'dual_rate_fleet':
            raise ValueError(
                f"dual-rate checkpoint kind mismatch: {sig.get('kind')!r}")
        if sig.get('supply') != self.supply:
            raise ValueError(
                f"dual-rate checkpoint supply={sig.get('supply')!r} conflicts "
                f"with agent supply={self.supply!r}; explicit arm distinction required")
        if sig.get('fast_schema') != FAST_CHASE_SCHEMA_VERSION:
            raise ValueError(
                f"dual-rate fast schema mismatch: {sig.get('fast_schema')!r}")
        if int(sig.get('fast_obs_dim')) != FAST_CHASE_OBS_DIM:
            raise ValueError('dual-rate fast obs_dim mismatch')
        if list(sig.get('fast_obs_fields')) != list(FAST_CHASE_OBS_FIELDS):
            raise ValueError('dual-rate fast observation fields mismatch')

    def _validate_checkpoint(self, checkpoint: dict, *,
                             weights_only: bool = False) -> None:
        if not isinstance(checkpoint, dict):
            raise ValueError('dual-rate checkpoint payload must be a dict')
        sig = checkpoint.get('dual_rate_signature')
        fast_payload = checkpoint.get('fast_chase')
        require_complete = not bool(weights_only)
        if self.supply == 'learned':
            if sig is None:
                if not isinstance(fast_payload, dict):
                    raise ValueError(
                        'checkpoint has no fast_chase payload; learned dual-rate arm '
                        'cannot silently reinitialize fast policy')
                raise ValueError(
                    'learned dual-rate checkpoint missing dual_rate_signature')
            self._validate_dual_rate_signature(sig)
            if not isinstance(fast_payload, dict):
                raise ValueError(
                    'checkpoint has no fast_chase payload; learned dual-rate arm '
                    'cannot silently reinitialize fast policy')
            if self.fast is None:
                raise ValueError('learned arm has no FastChaseAgent instance')
            self.fast._validate_checkpoint(
                fast_payload, weights_only=weights_only,
                require_complete=require_complete)
            fp_sig = fast_payload.get('model_signature') or {}
            if sig.get('fast_entropy_method') != fp_sig.get('entropy_method'):
                raise ValueError('dual-rate signature/fast payload entropy mismatch')
            fp_std = validate_fast_chase_input_std_metadata(
                fp_sig.get('input_standardization'),
                expected_obs_dim=self.fast.obs_dim)
            if sig.get('fast_input_std_schema') != fp_std['schema'] or \
                    sig.get('fast_input_std_digest') != fp_std['digest']:
                raise ValueError(
                    'dual-rate signature/fast payload input standardization mismatch')
            self.slow._validate_checkpoint(
                _slow_only_view(checkpoint), weights_only=weights_only,
                require_complete=require_complete, require_signature=True)
        elif self.supply == 'rule':
            if fast_payload is not None:
                raise ValueError(
                    'rule-supply arm cannot load a checkpoint containing fast weights'
                    ' (even if signatures were removed)')
            if sig is not None:
                self._validate_dual_rate_signature(sig)
                self.slow._validate_checkpoint(
                    _slow_only_view(checkpoint), weights_only=weights_only,
                    require_complete=require_complete, require_signature=True)
            else:
                # No signature: pure legacy slow-only checkpoint remains compatible.
                self.slow._validate_checkpoint(
                    _slow_only_view(checkpoint), weights_only=weights_only,
                    require_complete=False, require_signature=False)
        else:
            raise ValueError(f'unknown dual-rate supply {self.supply!r}')

    def _restore_checkpoint(self, checkpoint: dict, *,
                            weights_only: bool = False) -> None:
        self._validate_checkpoint(checkpoint, weights_only=weights_only)
        slow_view = _slow_only_view(checkpoint)
        is_composite = (checkpoint.get('dual_rate_signature') is not None)
        self.slow._restore_checkpoint(
            slow_view, weights_only=weights_only,
            require_complete=(is_composite and not weights_only),
            require_signature=is_composite)
        if self.supply == 'learned':
            self.fast._restore_checkpoint(
                checkpoint['fast_chase'], weights_only=weights_only)

    def load(self, path: str, weights_only: bool = False) -> dict:
        ckpt = torch.load(path, map_location=self.device, weights_only=False)
        if weights_only:
            ckpt = {k: v for k, v in ckpt.items() if k not in _WEIGHTS_ONLY_STRIP}
            if isinstance(ckpt.get('fast_chase'), dict):
                strip_fast = set(_WEIGHTS_ONLY_STRIP) | {
                    'fast_optimizer_state_dict', 'fast_training_step',
                    'fast_value_norm_mean', 'fast_value_norm_std',
                    'fast_value_norm_count', 'fast_reward_rms_mean',
                    'fast_reward_rms_var', 'fast_reward_rms_count',
                    'fast_torch_rng_state', 'fast_np_rng_state',
                }
                ckpt['fast_chase'] = {
                    k: v for k, v in ckpt['fast_chase'].items()
                    if k not in strip_fast}
        self._restore_checkpoint(ckpt, weights_only=weights_only)
        return ckpt

    def load_for_evaluation(self, path: str):
        return self.load(path, weights_only=False)


class DualRateFleetInteraction:
    """Interaction wrapper implementing slow observe + fast raw-step observation."""

    def __init__(self, agent, env, num_agents, act_dim, decision_interval=1,
                 deterministic_eval=False, store_fast=True,
                 probe_online_diag=False, **kwargs):
        if not hasattr(agent, 'fast') or not hasattr(agent, 'select_actions'):
            raise ValueError('DualRateFleetInteraction requires DualRateFleetAgent')
        self.agent = agent
        self.env = env
        self.num_agents = int(num_agents)
        self.act_dim = int(act_dim)
        self.decision_interval = int(decision_interval)
        self.deterministic_eval = bool(deterministic_eval)
        self.probe_online_diag = bool(probe_online_diag)
        self.requires_raw_step_observer = True
        self.provider = attach_fast_provider(
            env, agent, deterministic=deterministic_eval, store=store_fast)
        if self.probe_online_diag and getattr(agent, 'fast', None) is not None:
            agent.fast._probe_capture = True
        self._probe_fast_rows = []
        self.last_fast_records = []
        # Observation patch (read-only; no RNG/trajectory effect).  Kept on the
        # interaction so parallel workers can return their per-trajectory sums.
        self._training_limit_n = float(TRAINING_LIMIT_PEAK_KN) * 1000.0
        self._log_context = {'episode': None, 'trajectory_index': None}
        self._last_slow_obs = None
        self._last_slow_actions = None
        self._last_slow_env_act = None
        self._last_slow_log_prob = None
        self.reset_observation_stats()

    _OBS_COUNTER_KEYS = (
        'expected_decisions', 'decisions', 'learned_decisions', 'rule_decisions',
        'switch_on', 'log_std_sum', 'log_std_sq_sum', 'noise_std_sum',
        'noise_std_sq_sum', 'entropy_sum', 'entropy_sq_sum',
    )

    @staticmethod
    def _empty_obs_stats():
        return {k: (0 if k in ('expected_decisions', 'decisions',
                               'learned_decisions', 'rule_decisions', 'switch_on')
                     else 0.0)
                for k in DualRateFleetInteraction._OBS_COUNTER_KEYS}

    def reset_observation_stats(self):
        self._obs_stats = self._empty_obs_stats()
        self._limit_events = []
        self._traj_peak_force_n = 0.0
        if hasattr(self, '_probe_fast_rows'):
            self._probe_fast_rows = []

    def reset_trajectory_tracking(self):
        self._traj_peak_force_n = 0.0

    def set_log_context(self, episode=None, trajectory_index=None):
        self._log_context = {
            'episode': None if episode is None else int(episode),
            'trajectory_index': (None if trajectory_index is None
                                 else int(trajectory_index)),
        }

    def export_observation_stats(self):
        return {'obs_stats': dict(self._obs_stats),
                'limit_events': [_jsonable(ev) for ev in self._limit_events]}

    def merge_observation_stats(self, payload):
        if not isinstance(payload, dict):
            return
        counters = payload.get('obs_stats') if 'obs_stats' in payload else payload
        if isinstance(counters, dict):
            for k in self._OBS_COUNTER_KEYS:
                if k in counters:
                    self._obs_stats[k] = (self._obs_stats.get(k, 0)
                                          + counters[k])
        events = payload.get('limit_events')
        if isinstance(events, list):
            self._limit_events.extend(events)

    def _summarize_obs_stats(self):
        s = self._obs_stats
        decisions = int(s.get('decisions', 0))
        expected = int(s.get('expected_decisions', 0))
        learned = int(s.get('learned_decisions', 0))
        switch_on = int(s.get('switch_on', 0))

        def mean_std(sum_key, sq_key, n):
            if n <= 0:
                return None, None
            mean = float(s.get(sum_key, 0.0)) / n
            var = max(0.0, float(s.get(sq_key, 0.0)) / n - mean * mean)
            return mean, float(np.sqrt(var))

        noise_mean, noise_std = mean_std('noise_std_sum', 'noise_std_sq_sum',
                                         learned)
        log_std_mean, log_std_std = mean_std('log_std_sum', 'log_std_sq_sum',
                                             learned)
        ent_mean, ent_std = mean_std('entropy_sum', 'entropy_sq_sum', learned)
        return {
            'fast_rollout_decisions': decisions,
            'fast_expected_decisions': expected,
            'fast_valid_decision_fraction': (
                float(decisions / expected) if expected > 0 else None),
            'fast_learned_decisions': learned,
            'fast_rule_decisions': int(s.get('rule_decisions', 0)),
            'fast_switch_rate_rollout': (
                float(switch_on / decisions) if decisions > 0 else None),
            'fast_noise_std_mean': noise_mean,
            'fast_noise_std_std': noise_std,
            'fast_log_std_mean': log_std_mean,
            'fast_log_std_std': log_std_std,
            'fast_sample_entropy_mean': ent_mean,
            'fast_sample_entropy_std': ent_std,
        }

    def _build_limit_event(self, info, peak_n, events):
        env = self.env
        raw_step = max(0, int(getattr(env, 'steps', 1)) - 1)
        dt = float(getattr(env, 'dt', 0.1))
        slow_sampled = _jsonable(self._last_slow_env_act)
        slow_det = None
        if self._last_slow_obs is not None:
            try:
                det_actions, det_lp = self.agent.select_actions(
                    self._last_slow_obs, deterministic=True)
                slow_det = {
                    'action': _jsonable(
                        np.asarray(det_actions, dtype=np.float32).reshape(
                            self.num_agents, self.act_dim)),
                    'log_prob': _jsonable(det_lp),
                }
            except Exception as exc:  # logging must not disturb training
                slow_det = {'error': f'{type(exc).__name__}: {exc}'}
        fast_agent = getattr(self.agent, 'fast', None)
        supply = getattr(env, 'follower_chase_fast_supply', None)
        fast_list = []
        for ev in events:
            if not isinstance(ev, dict):
                continue
            ti = int(ev.get('ti', -1))
            aux = ev.get('fast_aux') if isinstance(ev.get('fast_aux'), dict) else {}
            sampled_b = _py_scalar(ev.get('b'))
            sampled = {
                'b': sampled_b,
                'switch_state': ('on' if sampled_b == 1 else 'off'),
                'z': _py_scalar(ev.get('z')),
                'x': _py_scalar(ev.get('x')),
                'v_req_mps': _py_scalar(ev.get('v_req_mps')),
                'v_req_clipped_mps': _py_scalar(ev.get('v_req_clipped_mps')),
                'decoded_v_bound_min': _py_scalar(ev.get('decoded_v_bound_min')),
                'log_prob': _py_scalar(aux.get('log_prob', ev.get('log_prob'))),
                'log_std': _py_scalar(aux.get('log_std')),
                'noise_std': _py_scalar(aux.get('noise_std')),
                'entropy': _py_scalar(aux.get('entropy')),
                'switch_prob': _py_scalar(aux.get('switch_prob')),
                'mu': _py_scalar(aux.get('mu')),
            }
            det = None
            if fast_agent is not None and ev.get('obs') is not None:
                try:
                    obs_arr = np.asarray(ev['obs'], dtype=np.float32).reshape(1, -1)
                    out = fast_agent.select_follower(
                        obs_arr, ti, deterministic=True)
                    det_b = _py_scalar(out.get('b'))
                    det = {
                        'b': det_b,
                        'switch_state': ('on' if det_b == 1 else 'off'),
                        'z': _py_scalar(out.get('z')),
                        'x': _py_scalar(out.get('x')),
                        'mu': _py_scalar(out.get('mu')),
                        'log_std': _py_scalar(out.get('log_std')),
                        'noise_std': _py_scalar(out.get('noise_std')),
                        'v_req_mps': _py_scalar(out.get('v_req_mps')),
                        'log_prob': _py_scalar(out.get('log_prob')),
                        'entropy': _py_scalar(out.get('entropy')),
                        'switch_prob': _py_scalar(out.get('switch_prob')),
                    }
                except Exception as exc:
                    det = {'error': f'{type(exc).__name__}: {exc}'}
            elif supply == 'rule':
                det = {
                    'b': sampled_b,
                    'switch_state': sampled['switch_state'],
                    'z': sampled['z'],
                    'x': sampled['x'],
                    'v_req_mps': sampled['v_req_mps'],
                    'log_prob': sampled['log_prob'],
                    'entropy': sampled['entropy'],
                    'note': 'rule provider is deterministic (same-state output)',
                }
            fast_list.append({
                'ti': ti,
                'column': ev.get('column'),
                'obs': _jsonable(ev.get('obs')),
                'obs_detail': _jsonable(ev.get('obs_detail')),
                'sampled': sampled,
                'deterministic': det,
            })
        return {
            'schema': 'training_limit_violation_v1',
            'threshold_kN': float(self._training_limit_n / 1e3),
            'episode': self._log_context.get('episode'),
            'trajectory_index': self._log_context.get('trajectory_index'),
            'raw_step_index': raw_step,
            'time_s': float(raw_step + 1) * dt,
            'head_position_m': _py_scalar(info.get('head_position_m')),
            'peak_kN': float(peak_n / 1e3),
            'step_peak_n': float(peak_n),
            'slow_sampled_action': slow_sampled,
            'slow_deterministic_action': slow_det,
            'executed_actions': _jsonable(info.get('executed_actions')),
            'ab_request_mode': getattr(env, 'ab_request_mode', None),
            'fast_supply': supply,
            'fast_events': fast_list,
        }

    def _record_observation(self, info):
        events = info.get('fast_chase_events') or []
        if getattr(self.env, 'follower_chase_fast_policy', False):
            self._obs_stats['expected_decisions'] += max(
                0, int(getattr(self.env, 'num_trains', 1)) - 1)
        for ev in events:
            if not isinstance(ev, dict):
                continue
            self._obs_stats['decisions'] += 1
            b = _py_scalar(ev.get('b'))
            if b is not None:
                self._obs_stats['switch_on'] += int(b == 1)
            aux = ev.get('fast_aux')
            learned_ok = False
            if (isinstance(aux, dict) and aux.get('noise_std') is not None
                    and aux.get('entropy') is not None):
                try:
                    ls = float(aux.get('log_std', np.nan))
                    ns = float(aux['noise_std'])
                    ent = float(aux['entropy'])
                except (TypeError, ValueError):
                    ls = ns = ent = np.nan
                if np.isfinite(ls) and np.isfinite(ns) and np.isfinite(ent):
                    learned_ok = True
                    self._obs_stats['learned_decisions'] += 1
                    self._obs_stats['log_std_sum'] += ls
                    self._obs_stats['log_std_sq_sum'] += ls * ls
                    self._obs_stats['noise_std_sum'] += ns
                    self._obs_stats['noise_std_sq_sum'] += ns * ns
                    self._obs_stats['entropy_sum'] += ent
                    self._obs_stats['entropy_sq_sum'] += ent * ent
            if not learned_ok:
                self._obs_stats['rule_decisions'] += 1
        step_peak = info.get('step_coupler_peak_n', None)
        if step_peak is None:
            return
        try:
            peak_n = float(step_peak)
        except (TypeError, ValueError):
            return
        if (not np.isfinite(peak_n)) or peak_n <= self._training_limit_n:
            return
        if peak_n <= self._traj_peak_force_n:
            return
        self._traj_peak_force_n = peak_n
        try:
            event = self._build_limit_event(info, peak_n, events)
        except Exception as exc:
            logger.warning('[obs] training-limit event skipped: %s', exc)
            return
        self._limit_events.append(_jsonable(event))

    def act(self, obs, step=0, horizon=1):
        flat = np.asarray(obs).flatten()
        actions, log_prob = self.agent.select_actions(
            flat, deterministic=self.deterministic_eval)
        env_act = actions.reshape(self.num_agents, self.act_dim)
        value = self.agent.get_value(flat)
        # Observation-only context for same-state deterministic comparison.
        self._last_slow_obs = np.asarray(flat, dtype=np.float32).copy()
        self._last_slow_actions = np.asarray(actions).copy()
        self._last_slow_env_act = np.asarray(env_act).copy()
        self._last_slow_log_prob = np.asarray(log_prob).copy()
        return env_act, value, (flat, actions, log_prob)

    def observe(self, obs, env_action, value, next_obs, reward, done, info, aux):
        flat, actions, log_prob = aux
        self.agent.store_transition(flat, actions, reward, log_prob, done, value)

    def observe_raw_step(self, r_step, done, info):
        if getattr(self.env, 'follower_chase_fast_policy', False):
            expected = int(self.env.num_trains) - 1
            self.last_fast_records = self.provider.commit(
                self.env, float(r_step), bool(done), expected)
        if isinstance(info, dict):
            if self.probe_online_diag:
                self._capture_probe_fast(r_step, done, info)
            self._record_observation(info)
        return self.last_fast_records

    def _capture_probe_fast(self, r_step, done, info):
        """Observation-only online fast transition context capture (no RNG)."""
        events = info.get('fast_chase_events') or []
        expected = int(getattr(self.env, 'num_trains', 3)) - 1
        if len(events) != expected:
            raise RuntimeError(
                f'probe fast event count {len(events)} != expected {expected}')
        evs = sorted(events, key=lambda e: int(e.get('ti', -1)))
        if [int(ev.get('ti', -1)) for ev in evs] != list(range(1, expected + 1)):
            raise RuntimeError('probe fast event follower order invalid')
        if len(evs) != 2:
            raise RuntimeError('probe online diag expects exactly 2 followers')
        dt = float(getattr(self.env, 'dt', 0.1))
        idx = len(self._probe_fast_rows)
        row = {
            'fast_obs': [], 'b_sampled': [], 'z_sampled': [], 'x_sampled': [],
            'v_req_mps': [], 'v_req_clipped_mps': [], 'log_prob_old': [],
            'mu': [], 'log_std': [], 'noise_std': [], 'switch_prob': [],
            'entropy': [], 'coord_vmin_adj': [], 'decoded_v_bound_min': [],
            'lift': [], 'gap_err_control_m': [], 'lead_tail_position_m': [],
            'self_head_position_m': [], 'target_effective_gap_m': [],
            'lead_head_speed_mps': [], 'self_head_speed_mps': [],
        }
        for ev in evs:
            detail = ev.get('obs_detail')
            aux = ev.get('fast_aux') or {}
            if not isinstance(detail, dict) or not isinstance(aux, dict):
                raise RuntimeError('probe fast event missing obs_detail/fast_aux')
            obs = np.asarray(ev.get('obs'), dtype=np.float32)
            if obs.shape != (8,) or not np.isfinite(obs).all():
                raise RuntimeError(f'probe fast obs invalid: {obs.shape}')
            def _f(key, src=detail):
                val = src.get(key)
                if val is None or isinstance(val, (bool, np.bool_)):
                    raise RuntimeError(f'probe fast detail missing {key}')
                out = float(val)
                if not np.isfinite(out):
                    raise RuntimeError(f'probe fast detail non-finite {key}')
                return out
            def _a(key):
                val = aux.get(key, ev.get(key))
                if val is None or isinstance(val, (bool, np.bool_)):
                    raise RuntimeError(f'probe fast action missing {key}')
                out = float(val)
                if not np.isfinite(out):
                    raise RuntimeError(f'probe fast action non-finite {key}')
                return out
            coord = float(ev.get('coord_vmin_adj'))
            decoded = float(ev.get('decoded_v_bound_min'))
            if not (np.isfinite(coord) and np.isfinite(decoded)):
                raise RuntimeError('probe fast coord/decoded non-finite')
            row['fast_obs'].append(obs)
            row['b_sampled'].append(int(ev.get('b')))
            row['z_sampled'].append(_a('z'))
            row['x_sampled'].append(_a('x'))
            row['v_req_mps'].append(_a('v_req_mps'))
            row['v_req_clipped_mps'].append(
                float(np.clip(_a('v_req_mps'), self.env.v_min, self.env.v_max)))
            row['log_prob_old'].append(_a('log_prob'))
            row['mu'].append(_a('mu'))
            row['log_std'].append(_a('log_std'))
            row['noise_std'].append(_a('noise_std'))
            row['switch_prob'].append(_a('switch_prob'))
            row['entropy'].append(_a('entropy'))
            row['coord_vmin_adj'].append(coord)
            row['decoded_v_bound_min'].append(decoded)
            row['lift'].append(decoded - coord)
            row['gap_err_control_m'].append(_f('gap_err_control_m'))
            row['lead_tail_position_m'].append(_f('lead_tail_position_m'))
            row['self_head_position_m'].append(_f('self_head_position_m'))
            row['target_effective_gap_m'].append(_f('target_effective_gap_m'))
            row['lead_head_speed_mps'].append(_f('lead_head_speed_mps'))
            row['self_head_speed_mps'].append(_f('self_head_speed_mps'))
        leader_head = info.get('head_position_m')
        if leader_head is None or not np.isfinite(float(leader_head)):
            raise RuntimeError('probe info missing finite head_position_m')
        step_peak = info.get('step_coupler_peak_n')
        row['head_position_m'] = [
            float(leader_head), row['self_head_position_m'][0],
            row['self_head_position_m'][1]]
        row['raw_step_index'] = idx
        row['time_s'] = float(idx + 1) * dt
        row['reward'] = float(r_step)
        row['done'] = bool(done)
        row['step_peak_coupler_n'] = (
            float(step_peak) if step_peak is not None
            and np.isfinite(float(step_peak)) else float('nan'))
        self._probe_fast_rows.append(row)

    def export_probe_fast_context(self):
        if not self.probe_online_diag:
            return None
        rows = self._probe_fast_rows
        if not rows:
            raise RuntimeError('probe fast context empty during export')
        vector2 = ('b_sampled', 'z_sampled', 'x_sampled', 'v_req_mps',
                   'v_req_clipped_mps', 'log_prob_old', 'mu', 'log_std',
                   'noise_std', 'switch_prob', 'entropy', 'coord_vmin_adj',
                   'decoded_v_bound_min', 'lift', 'gap_err_control_m',
                   'lead_tail_position_m', 'self_head_position_m',
                   'target_effective_gap_m', 'lead_head_speed_mps',
                   'self_head_speed_mps')
        out = {
            'fast_obs': np.asarray([r['fast_obs'] for r in rows], dtype=np.float32),
            'head_position_m': np.asarray(
                [r['head_position_m'] for r in rows], dtype=np.float64),
            'raw_step_index': np.asarray(
                [r['raw_step_index'] for r in rows], dtype=np.int64),
            'time_s': np.asarray([r['time_s'] for r in rows], dtype=np.float64),
            'reward': np.asarray([r['reward'] for r in rows], dtype=np.float64),
            'done': np.asarray([r['done'] for r in rows], dtype=bool),
            'step_peak_coupler_n': np.asarray(
                [r['step_peak_coupler_n'] for r in rows], dtype=np.float64),
            'trajectory_index': self._log_context.get('trajectory_index'),
            'episode': self._log_context.get('episode'),
        }
        for key in vector2:
            if key == 'b_sampled':
                out[key] = np.asarray([r[key] for r in rows], dtype=np.int64)
            else:
                out[key] = np.asarray([r[key] for r in rows], dtype=np.float64)
        return out

    def save_probe_online_diag(self, cfg, episode, results):
        """Write per-episode/worker online fast transitions + GAE/value arrays."""
        if not self.probe_online_diag:
            return None
        fast = getattr(self.agent, 'fast', None)
        diag = getattr(fast, '_last_update_diag', None) if fast is not None else None
        if not isinstance(diag, dict):
            raise RuntimeError('probe fast update diag missing; refusing silent gap')
        lengths = []
        for i, res in enumerate(results):
            ctx = res.get('probe_fast_context') if isinstance(res, dict) else None
            if not isinstance(ctx, dict):
                raise RuntimeError(f'probe fast context missing for worker {i}')
            n_ctx = int(ctx['reward'].shape[0])
            n_buf = len(res.get('fast_buffer') or [])
            if n_ctx != n_buf:
                raise RuntimeError(
                    f'probe context/buffer length mismatch worker {i}: '
                    f'{n_ctx} != {n_buf}')
            lengths.append(n_ctx)
        total = int(diag['value_denorm'].shape[0])
        if sum(lengths) != total:
            raise RuntimeError(
                f'probe update rows {total} != sum worker rows {sum(lengths)}')
        out_dir = Path(cfg.results_dir) / 'online_diag' / f'ep{int(episode):02d}'
        out_dir.mkdir(parents=True, exist_ok=True)
        scalar_keys = (
            'value_norm_mean_before', 'value_norm_std_before',
            'value_norm_mean_after', 'value_norm_std_after',
            'value_norm_count_after', 'reward_rms_mean_after',
            'reward_rms_var_after', 'reward_rms_count_after',
            'optimizer_steps', 'approx_kl', 'approx_kl_mean',
            'fast_switch_rate', 'fast_active_fraction')
        update_keys = (
            'value_denorm', 'value_raw', 'gae_raw', 'return_target',
            'return_target_clipped', 'advantage_normalized',
            'return_norm_target', 'mask')
        start = 0
        manifest = {
            'schema': 't26_online_diag_fast_episode_v1',
            'probe_only': True, 'not_for_acceptance': True,
            'episode': int(episode), 'workers': len(results),
            'worker_raw_steps': lengths,
            'update_summary': {k: diag.get(k) for k in scalar_keys},
        }
        for w, res in enumerate(results):
            stop = start + lengths[w]
            ctx = res['probe_fast_context']
            payload = {}
            for k, v in ctx.items():
                if k in ('trajectory_index', 'episode'):
                    continue
                payload[k] = np.asarray(v)
            for key in update_keys:
                payload[key] = np.asarray(diag[key][start:stop])
            payload['b_buffer'] = np.asarray(diag['b'][start:stop], dtype=np.int64)
            payload['z_buffer'] = np.asarray(diag['z'][start:stop], dtype=np.float32)
            payload['log_prob_old_buffer'] = np.asarray(
                diag['log_prob_old'][start:stop], dtype=np.float32)
            payload['reward_buffer'] = np.asarray(
                diag['reward'][start:stop], dtype=np.float64)
            payload['done_buffer'] = np.asarray(
                diag['done'][start:stop], dtype=bool)
            if not np.array_equal(payload['b_buffer'], payload['b_sampled']):
                raise RuntimeError(f'probe buffer/context b mismatch worker {w}')
            if not np.allclose(payload['z_buffer'], payload['z_sampled'],
                               atol=1e-6, rtol=1e-6):
                raise RuntimeError(f'probe buffer/context z mismatch worker {w}')
            if not np.array_equal(payload['reward_buffer'], payload['reward']):
                raise RuntimeError(f'probe buffer/context reward mismatch worker {w}')
            if not np.array_equal(payload['done_buffer'], payload['done']):
                raise RuntimeError(f'probe buffer/context done mismatch worker {w}')
            np.savez_compressed(
                out_dir / f'worker{w}.npz',
                probe_only=np.array(True), not_for_acceptance=np.array(True),
                episode=np.array(int(episode), dtype=np.int64),
                worker=np.array(int(w), dtype=np.int64),
                trajectory_index=np.array(
                    ctx.get('trajectory_index') if ctx.get('trajectory_index') is not None
                    else -1, dtype=np.int64),
                **payload)
            start = stop
        (out_dir / 'manifest.json').write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
        return str(out_dir)

    def end_episode(self):
        metrics = self.agent.update()
        out = dict(metrics)
        if getattr(self.agent, 'fast', None) is not None:
            fm = self.agent.fast.update()
            out['fast_update'] = dict(fm)
            out['fast_total_loss'] = float(fm.get('total_loss', 0.0))
            out['fast_policy_loss'] = float(fm.get('policy_loss', 0.0))
            out['fast_value_loss'] = float(fm.get('value_loss', 0.0))
            out['fast_entropy'] = float(fm.get('entropy', 0.0))
            out['fast_approx_kl'] = float(fm.get('approx_kl', 0.0))
            out['fast_approx_kl_mean'] = float(fm.get('approx_kl_mean', 0.0))
            out['fast_true_objective'] = float(fm.get('true_objective', 0.0))
            out['fast_optimizer_steps'] = float(fm.get('optimizer_steps', 0.0))
            out['fast_update_applied'] = float(fm.get('update_applied', 0.0))
            out['fast_grad_norm'] = float(fm.get('grad_norm', 0.0))
            out['fast_value_norm_mean'] = float(fm.get('value_norm_mean', 0.0))
            out['fast_value_norm_std'] = float(fm.get('value_norm_std', 0.0))
            out['fast_switch_rate_update'] = float(
                fm.get('fast_switch_rate', 0.0))
            out['fast_active_fraction'] = float(
                fm.get('fast_active_fraction', 0.0))
            out['fast_training_step'] = int(self.agent.fast.training_step)
        out.update(self._summarize_obs_stats())
        out['limit_events'] = list(self._limit_events)
        self.reset_observation_stats()
        return out
