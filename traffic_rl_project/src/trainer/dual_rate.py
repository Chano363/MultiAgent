"""Dual-rate (slow 1 s + fast 0.1 s chase) orchestration and composite checkpoint.

B1-B5 implementation for ADR-132.  Default-off fleet runs never import/use
this path; explicit ``follower_chase_fast_policy=True`` is required.
"""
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
            'aux': {'supply': 'learned', 'log_prob': lp, 'z': z, 'x': float(out['x'])},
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
                 deterministic_eval=False, store_fast=True, **kwargs):
        if not hasattr(agent, 'fast') or not hasattr(agent, 'select_actions'):
            raise ValueError('DualRateFleetInteraction requires DualRateFleetAgent')
        self.agent = agent
        self.env = env
        self.num_agents = int(num_agents)
        self.act_dim = int(act_dim)
        self.decision_interval = int(decision_interval)
        self.deterministic_eval = bool(deterministic_eval)
        self.requires_raw_step_observer = True
        self.provider = attach_fast_provider(
            env, agent, deterministic=deterministic_eval, store=store_fast)
        self.last_fast_records = []

    def act(self, obs, step=0, horizon=1):
        flat = np.asarray(obs).flatten()
        actions, log_prob = self.agent.select_actions(
            flat, deterministic=self.deterministic_eval)
        env_act = actions.reshape(self.num_agents, self.act_dim)
        value = self.agent.get_value(flat)
        return env_act, value, (flat, actions, log_prob)

    def observe(self, obs, env_action, value, next_obs, reward, done, info, aux):
        flat, actions, log_prob = aux
        self.agent.store_transition(flat, actions, reward, log_prob, done, value)

    def observe_raw_step(self, r_step, done, info):
        if getattr(self.env, 'follower_chase_fast_policy', False):
            expected = int(self.env.num_trains) - 1
            self.last_fast_records = self.provider.commit(
                self.env, float(r_step), bool(done), expected)
        return self.last_fast_records

    def end_episode(self):
        metrics = self.agent.update()
        if getattr(self.agent, 'fast', None) is not None:
            fm = self.agent.fast.update()
            out = dict(metrics)
            out['fast_update'] = fm
            out['fast_total_loss'] = float(fm.get('total_loss', 0.0))
            out['fast_policy_loss'] = float(fm.get('policy_loss', 0.0))
            out['fast_value_loss'] = float(fm.get('value_loss', 0.0))
            out['fast_entropy'] = float(fm.get('entropy', 0.0))
            out['fast_approx_kl'] = float(fm.get('approx_kl', 0.0))
            return out
        return metrics
