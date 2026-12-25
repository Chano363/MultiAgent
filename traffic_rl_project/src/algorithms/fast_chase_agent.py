"""Fast (0.1 s) chase policy and local critic for the dual-rate B1-B5 interface.

Action semantics (frozen in ADR-132 / PROGRESS 2026-12 §4.27-4.33):
- switch b in {0, 1};
- when b=1, target speed v_req is bounded in [v_min, v_max] through a
  logistic-normal parameterization x = sigmoid(z), v_req = v_min +
  (v_max-v_min)*x;
- when b=0 the target is ignored and its continuous log-probability/target
  loss is masked (switch probability only).

The policy is shared by the follower trains (ti > 0). The value head is a
local causal value V(o_f, role); no future/post-step/unadvanced-tail state
is used by the actor or value inputs.
"""
import copy
import hashlib
import json
import logging
from typing import Dict, Optional

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch import optim

from .base_agent import (
    BaseRLAgent, validate_adam_state_dict, validate_np_rng_state,
    validate_state_dict_finite, validate_torch_rng_state,
)
from .mappo_agent import RunningMeanStd, ValueNorm

logger = logging.getLogger('FastChaseAgent')

# Eight causal fields.  Position fields use the reversible float64 relative
# transform documented in the env observation schema: lead_tail_position_m
# is recovered as self_head_position_m + lead_tail_minus_self_head_m.
FAST_CHASE_OBS_FIELDS = (
    'lead_tail_minus_self_head_m',
    'self_head_position_m',
    'lead_head_speed_mps',
    'self_head_speed_mps',
    'target_effective_gap_m',
    'target_valid',
    'cyclic_before',
    'follower_role_is_tail',
)
FAST_CHASE_OBS_DIM = len(FAST_CHASE_OBS_FIELDS)
FAST_CHASE_SCHEMA_VERSION = 'fast_chase_v1'
FAST_CHASE_INPUT_STD_SCHEMA = 'fast_chase_input_std_v1'
FAST_CHASE_INPUT_STD_SCALE_FLOOR = 1e-6
FAST_CHASE_INPUT_STD_DTYPE = 'float64'
FAST_CHASE_INPUT_STD_PRECISION = (
    'statistics_float64; affine_normalization_float64; '
    'cast_to_float32_before_first_linear'
)

_REQUIRED_INPUT_STD_KEYS = (
    'schema', 'fields', 'obs_dim', 'stat_dtype', 'std_ddof', 'scale_floor',
    'normalization_precision', 'n_train_rows', 'train_row_slice',
    'holdout_start_row', 'constant_columns', 'scale_floored_columns',
    'mean', 'std', 'scale', 'digest',
)


def canonical_fast_chase_input_std_digest(metadata: dict) -> str:
    """Canonical SHA-256 digest over all metadata except the digest itself."""
    if not isinstance(metadata, dict):
        raise ValueError('fast chase input standardization metadata must be a dict')
    payload = {k: v for k, v in metadata.items() if k != 'digest'}
    try:
        raw = json.dumps(payload, sort_keys=True, separators=(',', ':'),
                         ensure_ascii=True, allow_nan=False).encode('utf-8')
    except (TypeError, ValueError) as exc:
        raise ValueError(
            'fast chase input standardization metadata is not canonical JSON') from exc
    return hashlib.sha256(raw).hexdigest()


def _validate_float_vector(values, name: str, obs_dim: int) -> list:
    if not isinstance(values, (list, tuple)) or len(values) != obs_dim:
        raise ValueError(f'fast chase input standardization {name} shape mismatch')
    out = []
    for value in values:
        if isinstance(value, bool) or not isinstance(
                value, (int, float, np.integer, np.floating)):
            raise ValueError(
                f'fast chase input standardization {name} entries must be numeric')
        as_float = float(value)
        if not np.isfinite(as_float):
            raise ValueError(
                f'fast chase input standardization {name} contains non-finite values')
        out.append(as_float)
    return out


def validate_fast_chase_input_std_metadata(
        metadata: dict, *, expected_fields=FAST_CHASE_OBS_FIELDS,
        expected_obs_dim: int = FAST_CHASE_OBS_DIM) -> dict:
    """Validate standardization schema/fields/values and canonical digest.

    This checks internal consistency only.  Callers with access to the saved
    raw training split must additionally recompute statistics from that split
    and compare (see dual_rate_e4._check_single_arm).
    """
    if not isinstance(metadata, dict):
        raise ValueError('fast chase input standardization metadata missing/invalid')
    missing = [key for key in _REQUIRED_INPUT_STD_KEYS if key not in metadata]
    if missing:
        raise ValueError(
            f'fast chase input standardization metadata missing fields: {missing}')
    fields = list(metadata.get('fields') or [])
    if tuple(fields) != tuple(expected_fields):
        raise ValueError(
            'fast chase input standardization field order mismatch')
    if len(fields) != expected_obs_dim:
        raise ValueError('fast chase input standardization obs_dim mismatch')
    if metadata.get('obs_dim') != expected_obs_dim or isinstance(
            metadata.get('obs_dim'), bool):
        raise ValueError('fast chase input standardization obs_dim mismatch')
    if metadata.get('schema') != FAST_CHASE_INPUT_STD_SCHEMA:
        raise ValueError(
            f"fast chase input standardization schema mismatch: "
            f"{metadata.get('schema')!r}")
    if metadata.get('stat_dtype') != FAST_CHASE_INPUT_STD_DTYPE:
        raise ValueError('fast chase input standardization stat_dtype mismatch')
    if metadata.get('std_ddof') != 0 or isinstance(metadata.get('std_ddof'), bool):
        raise ValueError('fast chase input standardization std_ddof must be 0')
    try:
        scale_floor = float(metadata.get('scale_floor'))
    except (TypeError, ValueError) as exc:
        raise ValueError('fast chase input standardization scale_floor invalid') from exc
    if not np.isfinite(scale_floor) or scale_floor != FAST_CHASE_INPUT_STD_SCALE_FLOOR:
        raise ValueError('fast chase input standardization scale_floor mismatch')
    if metadata.get('normalization_precision') != FAST_CHASE_INPUT_STD_PRECISION:
        raise ValueError('fast chase input standardization precision mismatch')
    n_rows = metadata.get('n_train_rows')
    if isinstance(n_rows, bool) or not isinstance(n_rows, (int, np.integer)) or n_rows <= 0:
        raise ValueError('fast chase input standardization n_train_rows invalid')
    n_rows = int(n_rows)
    tr_slice = metadata.get('train_row_slice')
    if (not isinstance(tr_slice, (list, tuple)) or len(tr_slice) != 2
            or any(isinstance(v, bool) or not isinstance(v, (int, np.integer))
                   for v in tr_slice)
            or [int(v) for v in tr_slice] != [0, n_rows]):
        raise ValueError('fast chase input standardization train_row_slice invalid')
    holdout_start = metadata.get('holdout_start_row')
    if isinstance(holdout_start, bool) or not isinstance(
            holdout_start, (int, np.integer)) or int(holdout_start) != n_rows:
        raise ValueError('fast chase input standardization holdout_start_row invalid')
    mean = _validate_float_vector(metadata.get('mean'), 'mean', expected_obs_dim)
    std = _validate_float_vector(metadata.get('std'), 'std', expected_obs_dim)
    scale = _validate_float_vector(metadata.get('scale'), 'scale', expected_obs_dim)
    if any(v < 0.0 for v in std):
        raise ValueError('fast chase input standardization std must be non-negative')
    if any(v <= 0.0 for v in scale):
        raise ValueError('fast chase input standardization scale must be positive')
    if any(v < FAST_CHASE_INPUT_STD_SCALE_FLOOR for v in scale):
        raise ValueError('fast chase input standardization scale below floor')
    expected_scale = [max(v, FAST_CHASE_INPUT_STD_SCALE_FLOOR) for v in std]
    if not np.array_equal(np.asarray(scale, dtype=np.float64),
                          np.asarray(expected_scale, dtype=np.float64)):
        raise ValueError(
            'fast chase input standardization scale does not equal max(std, floor)')
    expected_constant = [fields[j] for j in range(expected_obs_dim) if std[j] == 0.0]
    expected_floored = [fields[j] for j in range(expected_obs_dim)
                        if std[j] < FAST_CHASE_INPUT_STD_SCALE_FLOOR]
    if not isinstance(metadata.get('constant_columns'), list) or \
            metadata.get('constant_columns') != expected_constant:
        raise ValueError(
            'fast chase input standardization constant_columns mismatch')
    if not isinstance(metadata.get('scale_floored_columns'), list) or \
            metadata.get('scale_floored_columns') != expected_floored:
        raise ValueError(
            'fast chase input standardization scale_floored_columns mismatch')
    # Optional split metadata (recorded by the production BC split path).
    optional_ints = ('num_followers', 'block_steps', 'n_blocks', 'split_block',
                     'total_steps', 'total_rows', 'holdout_start_step')
    for key in optional_ints:
        if key in metadata and metadata[key] is not None:
            val = metadata[key]
            if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
                raise ValueError(f'fast chase input standardization {key} invalid')
            if key in ('num_followers', 'block_steps', 'n_blocks', 'split_block'):
                if int(val) <= 0:
                    raise ValueError(f'fast chase input standardization {key} invalid')
            elif int(val) < 0:
                raise ValueError(f'fast chase input standardization {key} invalid')
    if metadata.get('split_schema') is not None and not isinstance(
            metadata.get('split_schema'), str):
        raise ValueError('fast chase input standardization split_schema invalid')
    if metadata.get('train_fraction') is not None:
        try:
            tf = float(metadata['train_fraction'])
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'fast chase input standardization train_fraction invalid') from exc
        if not (0.0 < tf < 1.0):
            raise ValueError('fast chase input standardization train_fraction invalid')
    if metadata.get('total_rows') is not None:
        total_rows = int(metadata['total_rows'])
        if total_rows < n_rows:
            raise ValueError('fast chase input standardization total_rows invalid')
        if metadata.get('holdout_row_slice') is not None:
            hrs = metadata['holdout_row_slice']
            if (not isinstance(hrs, (list, tuple)) or len(hrs) != 2
                    or [int(v) for v in hrs] != [n_rows, total_rows]):
                raise ValueError(
                    'fast chase input standardization holdout_row_slice invalid')
        if metadata.get('total_steps') is not None:
            nf = metadata.get('num_followers')
            if nf is not None and int(metadata['total_steps']) != total_rows // int(nf):
                raise ValueError('fast chase input standardization total_steps invalid')
    if metadata.get('holdout_start_step') is not None and \
            metadata.get('num_followers') is not None:
        nf = int(metadata['num_followers'])
        if n_rows % nf != 0 or int(metadata['holdout_start_step']) != n_rows // nf:
            raise ValueError(
                'fast chase input standardization holdout_start_step invalid')
    digest = metadata.get('digest')
    if not isinstance(digest, str) or len(digest) != 64 or \
            any(c not in '0123456789abcdef' for c in digest):
        raise ValueError('fast chase input standardization digest invalid')
    if canonical_fast_chase_input_std_digest(metadata) != digest:
        raise ValueError('fast chase input standardization digest mismatch')
    return copy.deepcopy(metadata)


def validate_fast_chase_input_std_state(
        policy_state: dict, metadata: dict, *,
        expected_obs_dim: int = FAST_CHASE_OBS_DIM) -> dict:
    """Validate saved policy input_mean/input_scale buffers against metadata."""
    meta = validate_fast_chase_input_std_metadata(
        metadata, expected_obs_dim=expected_obs_dim)
    if not isinstance(policy_state, dict):
        raise ValueError('fast chase policy state dict invalid')
    expected_tensors = {
        'input_mean': meta['mean'],
        'input_scale': meta['scale'],
    }
    for key, values in expected_tensors.items():
        if key not in policy_state:
            raise ValueError(
                f'fast chase policy state missing input standardization buffer {key}')
        tensor = policy_state[key]
        if not torch.is_tensor(tensor):
            raise ValueError(
                f'fast chase policy state {key} is not a tensor')
        if tuple(tensor.shape) != (expected_obs_dim,):
            raise ValueError(
                f'fast chase policy state {key} shape mismatch')
        if tensor.dtype != torch.float64:
            raise ValueError(
                f'fast chase policy state {key} must be float64')
        cpu = tensor.detach().cpu()
        if not bool(torch.isfinite(cpu).all()):
            raise ValueError(f'fast chase policy state {key} contains non-finite values')
        expected = torch.as_tensor(values, dtype=torch.float64)
        if not torch.equal(cpu, expected):
            raise ValueError(
                f'fast chase policy state {key} does not match metadata')
    return meta

# Gauss-Hermite quadrature for E[log sigmoid(Z) + log sigmoid(-Z)].
_GH_NODES, _GH_WEIGHTS = np.polynomial.hermite.hermgauss(32)


class FastChasePolicyNetwork(nn.Module):
    def __init__(self, obs_dim: int = FAST_CHASE_OBS_DIM,
                 hidden_sizes=(256, 128), log_std_min: float = -4.0,
                 log_std_max: float = 2.0, input_standardization: dict = None):
        super().__init__()
        layers = []
        dim = obs_dim
        for h in hidden_sizes:
            layers += [nn.Linear(dim, h), nn.LayerNorm(h), nn.Tanh()]
            dim = h
        self.backbone = nn.Sequential(*layers)
        self.head = nn.Linear(dim, 3)  # switch logit, target mu, target log_std
        for m in self.modules():
            if isinstance(m, nn.Linear):
                nn.init.orthogonal_(m.weight, gain=np.sqrt(2))
                nn.init.constant_(m.bias, 0.0)
        self.log_std_min = float(log_std_min)
        self.log_std_max = float(log_std_max)
        # Non-trainable input standardization buffers.  The buffers exist so
        # state_dict transfer carries them, but a freshly constructed network is
        # explicitly unbound and refuses forward until statistics are installed.
        self.register_buffer('input_mean', torch.zeros(obs_dim, dtype=torch.float64))
        self.register_buffer('input_scale', torch.ones(obs_dim, dtype=torch.float64))
        self._input_standardization = None
        self._input_norm_ready = False
        if input_standardization is not None:
            self.set_input_standardization(input_standardization)

    def assert_input_standardization_compatible(self, metadata: dict) -> dict:
        """Validate metadata and reject a conflicting already-bound statistic.

        Reads and validation only; never writes buffers or metadata.
        """
        meta = validate_fast_chase_input_std_metadata(
            metadata, expected_obs_dim=int(self.input_mean.numel()))
        if self._input_norm_ready:
            current = self.input_standardization_payload()
            if current['digest'] != meta['digest']:
                raise ValueError(
                    'fast chase input standardization already bound to '
                    'different statistics')
            return current
        return meta

    def set_input_standardization(self, metadata: dict) -> dict:
        """Install immutable float64 standardization metadata and buffers.

        A fresh/unbound network may bind once. Binding an identical statistic
        again is an idempotent no-op. Binding a different valid statistic to an
        already-bound network is rejected before any buffer or metadata write.
        """
        meta = self.assert_input_standardization_compatible(metadata)
        if self._input_norm_ready:
            return copy.deepcopy(self._input_standardization)
        mean_t = torch.as_tensor(meta['mean'], dtype=torch.float64,
                                 device=self.input_mean.device)
        scale_t = torch.as_tensor(meta['scale'], dtype=torch.float64,
                                  device=self.input_scale.device)
        with torch.no_grad():
            self.input_mean.copy_(mean_t)
            self.input_scale.copy_(scale_t)
        self._input_standardization = copy.deepcopy(meta)
        self._input_norm_ready = True
        return copy.deepcopy(meta)

    def input_standardization_payload(self) -> dict:
        if not self._input_norm_ready:
            raise RuntimeError(
                'fast chase input standardization not bound; refusing to use policy')
        meta = validate_fast_chase_input_std_metadata(
            self._input_standardization,
            expected_obs_dim=int(self.input_mean.numel()))
        validate_fast_chase_input_std_state(
            self.state_dict(), meta, expected_obs_dim=int(self.input_mean.numel()))
        return copy.deepcopy(meta)

    def forward(self, obs: torch.Tensor):
        if not self._input_norm_ready:
            raise RuntimeError(
                'fast chase input standardization not bound; refusing to run '
                'unnormalized policy')
        if not torch.is_tensor(obs) or obs.ndim != 2 or \
                int(obs.shape[1]) != int(self.input_mean.numel()):
            raise ValueError('fast chase observation shape does not match obs_dim')
        if not bool(torch.isfinite(obs).all()):
            raise ValueError('fast chase observation contains non-finite values')
        if (not bool(torch.isfinite(self.input_mean).all())
                or not bool(torch.isfinite(self.input_scale).all())
                or not bool((self.input_scale > 0).all())):
            raise RuntimeError('fast chase input standardization buffers invalid')
        # Statistics and affine normalization are float64; the result is cast
        # once to the first Linear layer's float32 dtype before the backbone.
        normalized = ((obs.to(torch.float64) - self.input_mean)
                      / self.input_scale).to(self.backbone[0].weight.dtype)
        out = self.head(self.backbone(normalized))
        logits = out[:, 0]
        mu = out[:, 1]
        log_std = torch.clamp(out[:, 2], self.log_std_min, self.log_std_max)
        return logits, mu, log_std


class FastChaseValueNetwork(nn.Module):
    def __init__(self, obs_dim: int = FAST_CHASE_OBS_DIM,
                 hidden_sizes=(128, 64)):
        super().__init__()
        layers = []
        dim = obs_dim
        for h in hidden_sizes:
            layers += [nn.Linear(dim, h), nn.Tanh()]
            dim = h
        layers.append(nn.Linear(dim, 1))
        self.net = nn.Sequential(*layers)
        for m in self.modules():
            if isinstance(m, nn.Linear):
                nn.init.orthogonal_(m.weight, gain=1.0)
                nn.init.constant_(m.bias, 0.0)

    def forward(self, obs: torch.Tensor):
        return self.net(obs).squeeze(-1)


def derive_fast_discounts(gamma_slow: float, lambda_slow: float,
                          slow_decision_interval: int,
                          slow_dt: float, fast_dt: float = 0.1):
    """Derive fast per-raw-step gamma/lambda with the same physical horizon."""
    if not (0.0 < gamma_slow < 1.0 and 0.0 < lambda_slow <= 1.0):
        raise ValueError('slow gamma/lambda out of range')
    dt_slow = float(slow_decision_interval) * float(slow_dt)
    if dt_slow <= 0 or fast_dt <= 0:
        raise ValueError('time steps must be positive')
    gamma_fast = float(gamma_slow ** (fast_dt / dt_slow))
    horizon_s = (1.0 / (1.0 - gamma_slow * lambda_slow)) * dt_slow
    horizon_steps = horizon_s / fast_dt
    lambda_fast = (1.0 - 1.0 / horizon_steps) / gamma_fast
    if not (0.0 < lambda_fast <= 1.0 + 1e-12):
        raise ValueError(f'invalid fast lambda: {lambda_fast}')
    return {
        'slow_dt_s': dt_slow,
        'fast_dt_s': float(fast_dt),
        'slow_policy_horizon_s': float(horizon_s),
        'fast_policy_horizon_steps': float(horizon_steps),
        'fast_gamma': gamma_fast,
        'fast_gae_lambda': float(lambda_fast),
    }


class FastChaseAgent(BaseRLAgent):
    """Shared fast chase policy + local value + independent PPO optimizer."""

    def __init__(self, obs_dim: int = FAST_CHASE_OBS_DIM,
                 num_followers: int = 2, v_min: float = 11.111,
                 v_max: float = 75.0 / 3.6, gamma: float = 0.9998999549714793,
                 gae_lambda: float = 0.9990009450780426,
                 learning_rate: float = 3e-4, clip_epsilon: float = 0.15,
                 entropy_coef: float = 0.005, value_coef: float = 0.5,
                 epochs: int = 10, batch_size: int = 128,
                 max_grad_norm: float = 0.5, device: str = 'cpu',
                 value_norm_decay: float = 0.98,
                 log_std_min: float = -4.0, log_std_max: float = 2.0,
                 decision_interval: int = 1, physics_dt: float = 0.1,
                 entropy_quadrature_nodes: int = 32,
                 rng_seed: int = 0, input_standardization: Optional[dict] = None,
                 **kwargs):
        if int(obs_dim) != FAST_CHASE_OBS_DIM:
            raise ValueError(f'fast chase obs_dim must be {FAST_CHASE_OBS_DIM}')
        if int(num_followers) < 1:
            raise ValueError('fast chase requires at least one follower')
        if not (np.isfinite(v_min) and np.isfinite(v_max) and v_max > v_min):
            raise ValueError('invalid speed band for fast chase agent')
        self.obs_dim = int(obs_dim)
        self.act_dim = 2
        self.obs_fields = FAST_CHASE_OBS_FIELDS
        self.num_followers = int(num_followers)
        self.v_min = float(v_min)
        self.v_max = float(v_max)
        self.device = torch.device(device)
        self.gamma = float(gamma)
        self.gae_lambda = float(gae_lambda)
        self.decision_interval = int(decision_interval)
        self.physics_dt = float(physics_dt)
        self.clip_epsilon = float(clip_epsilon)
        self.entropy_coef = float(entropy_coef)
        self.value_coef = float(value_coef)
        self.epochs = int(epochs)
        self.batch_size = int(batch_size)
        self.max_grad_norm = float(max_grad_norm)
        self.target_kl = 0.01
        self.log_std_min = float(log_std_min)
        self.log_std_max = float(log_std_max)
        self.entropy_quadrature_nodes = int(entropy_quadrature_nodes)
        self.rng_seed = int(rng_seed)
        # Independent fast streams: sampling uses a private CPU torch.Generator
        # and minibatch shuffling a private numpy RandomState.  Neither fast
        # sampling nor fast updates consume the slow/global RNG streams.
        self._rng = torch.Generator(device='cpu')
        self._rng.manual_seed(self.rng_seed)
        self._np_rng = np.random.RandomState(self.rng_seed)
        # Network initialization must not advance the slow/global torch stream
        # either; restore the global state after constructing the modules.
        _torch_global_state = torch.get_rng_state()
        try:
            self.policy = FastChasePolicyNetwork(
                obs_dim=self.obs_dim, log_std_min=log_std_min,
                log_std_max=log_std_max).to(self.device)
            self.value = FastChaseValueNetwork(obs_dim=self.obs_dim).to(self.device)
        finally:
            torch.set_rng_state(_torch_global_state)
        self.optimizer = optim.Adam(
            list(self.policy.parameters()) + list(self.value.parameters()),
            lr=float(learning_rate), betas=(0.9, 0.999), weight_decay=1e-5)
        self.value_norm = ValueNorm(decay=value_norm_decay)
        self.reward_rms = RunningMeanStd()
        self.training_step = 0
        self._gh_nodes = torch.as_tensor(_GH_NODES, dtype=torch.float32,
                                         device=self.device)
        self._gh_weights = torch.as_tensor(_GH_WEIGHTS, dtype=torch.float32,
                                           device=self.device)
        self.entropy_method = (
            f'gauss-hermite-{int(entropy_quadrature_nodes)} '
            f'H(B)+P(B=1)*(H(Z)+E[logsigmoid(Z)+logsigmoid(-Z)])')
        # Observation-only probe capture hook (default off; never changes RNG/update).
        self._probe_capture = False
        self._last_update_diag = None
        self.buffer_states = None
        self.buffer_actions = None
        self.buffer_log_probs = None
        self.buffer_rewards = None
        self.buffer_dones = None
        self.buffer_values = None
        self.buffer_masks = None
        self._zero_stats_keys = ('total_loss', 'policy_loss', 'value_loss',
                                 'entropy', 'grad_norm', 'approx_kl',
                                 'value_norm_mean', 'value_norm_std',
                                 'fast_switch_rate', 'fast_active_fraction',
                                 'true_objective', 'optimizer_steps',
                                 'update_applied', 'approx_kl_mean')
        if input_standardization is not None:
            self.policy.set_input_standardization(input_standardization)

    # ------------------------------------------------------------------
    def bind_input_standardization(self, metadata: dict) -> dict:
        """Install train-split input standardization into the fast policy."""
        return self.policy.set_input_standardization(metadata)

    def require_input_standardization(self) -> dict:
        """Return validated metadata; fail closed if no statistics are bound."""
        return self.policy.input_standardization_payload()

    def input_standardization_payload(self) -> dict:
        return self.require_input_standardization()

    def _obs_tensor(self, obs) -> torch.Tensor:
        arr = np.asarray(obs, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        if arr.ndim != 2 or arr.shape[1] != self.obs_dim:
            raise ValueError(f'fast obs shape {arr.shape} does not match (*, {self.obs_dim})')
        if not np.all(np.isfinite(arr)):
            raise ValueError('fast chase observation contains non-finite values')
        return torch.as_tensor(arr, dtype=torch.float32, device=self.device)

    def _params(self, obs):
        obs_t = self._obs_tensor(obs)
        logits, mu, log_std = self.policy(obs_t)
        return logits, mu, log_std

    def _entropy_terms(self, logits, mu, log_std):
        ent_b = F.softplus(logits) - logits * torch.sigmoid(logits)
        sigma = torch.exp(log_std)
        hz = 0.5 * np.log(2.0 * np.pi * np.e) + log_std
        nodes = self._gh_nodes.to(device=logits.device, dtype=logits.dtype)
        weights = self._gh_weights.to(device=logits.device, dtype=logits.dtype)
        if self.entropy_quadrature_nodes != int(nodes.numel()):
            # Recompute quadrature if a caller requested a different node count.
            n = int(self.entropy_quadrature_nodes)
            npy_nodes, npy_w = np.polynomial.hermite.hermgauss(max(2, n))
            nodes = torch.as_tensor(npy_nodes, dtype=logits.dtype, device=logits.device)
            weights = torch.as_tensor(npy_w, dtype=logits.dtype, device=logits.device)
        zq = mu.unsqueeze(-1) + np.sqrt(2.0) * sigma.unsqueeze(-1) * nodes.unsqueeze(0)
        lj = F.logsigmoid(zq) + F.logsigmoid(-zq)
        jac_expect = (lj * weights.unsqueeze(0)).sum(dim=-1) / np.sqrt(np.pi)
        hx = hz + jac_expect
        return ent_b, hx

    def _joint_log_prob_and_entropy(self, logits, mu, log_std, b, z):
        """Return per-row joint log_prob and joint entropy in (b, x) space.

        p(b,x)=p(b)*p(x|b=1)^b; x=sigmoid(z).  The target x-space density
        includes the logit Jacobian.  Entropy uses
        H(B) + P(B=1) * H(X|B=1), with H(X|B=1) evaluated by 32-node
        Gauss-Hermite quadrature (error is recorded in the BC/test report).
        """
        b_t = torch.as_tensor(b, dtype=torch.float32, device=logits.device)
        z_t = torch.as_tensor(z, dtype=torch.float32, device=logits.device)
        logp_b = -F.binary_cross_entropy_with_logits(logits, b_t, reduction='none')
        z_safe = torch.where(b_t > 0, z_t, mu)
        sigma = torch.exp(log_std)
        logp_z = (-0.5 * np.log(2.0 * np.pi) - log_std
                  - 0.5 * ((z_safe - mu) / sigma) ** 2)
        log_jac = F.logsigmoid(z_safe) + F.logsigmoid(-z_safe)
        target_logp = logp_z - log_jac
        joint_logp = logp_b + torch.where(
            b_t > 0, target_logp, torch.zeros_like(target_logp))
        ent_b, hx = self._entropy_terms(logits, mu, log_std)
        joint_entropy = ent_b + torch.sigmoid(logits) * hx
        return joint_logp, joint_entropy, target_logp, ent_b, hx

    def get_log_prob_and_entropy(self, obs, b, z):
        logits, mu, log_std = self._params(obs)
        with torch.no_grad():
            joint, ent, target, ent_b, hx = self._joint_log_prob_and_entropy(
                logits, mu, log_std, b, z)
        return (joint.detach().cpu().numpy().astype(np.float32),
                ent.detach().cpu().numpy().astype(np.float32))

    def get_value(self, obs) -> np.ndarray:
        obs_t = self._obs_tensor(obs)
        with torch.no_grad():
            raw = self.value(obs_t).detach().cpu().numpy()
        return self.value_norm.denormalize(raw).astype(np.float32)

    def reseed_sampling(self, seed: int) -> None:
        """Reset only the private fast action-sampling stream.

        Used by parallel rollout workers so every trajectory has an explicit
        deterministic fast stream independent of both the slow stream and the
        worker's previous episode state.
        """
        self._rng.manual_seed(int(seed))

    def _sample_actions(self, logits, mu, log_std):
        # Draw from the private CPU generator, then copy to the module device.
        # The global (slow) torch RNG is untouched.
        u_b = torch.rand(logits.shape, generator=self._rng,
                         dtype=torch.float32).to(logits.device)
        b_t = (u_b < torch.sigmoid(logits)).to(torch.float32)
        eps = torch.randn(mu.shape, generator=self._rng,
                          dtype=torch.float32).to(mu.device)
        sigma = torch.exp(log_std)
        z_t = mu + sigma * eps
        return b_t, z_t

    def act(self, obs, deterministic: bool = False) -> Dict[str, np.ndarray]:
        obs_t = self._obs_tensor(obs)
        logits, mu, log_std = self.policy(obs_t)
        if deterministic:
            b_t = torch.where(logits >= 0, torch.ones_like(logits),
                              torch.zeros_like(logits))
            z_t = mu
        else:
            b_t, z_t = self._sample_actions(logits, mu, log_std)
        x_t = torch.sigmoid(z_t)
        v_req = (self.v_min + (self.v_max - self.v_min) * x_t).clamp(self.v_min, self.v_max)
        joint, ent, target, ent_b, hx = self._joint_log_prob_and_entropy(
            logits, mu, log_std, b_t, z_t)
        values = self.get_value(obs)
        return {
            'b': b_t.detach().cpu().numpy().astype(np.int64),
            'z': z_t.detach().cpu().numpy().astype(np.float32),
            'x': x_t.detach().cpu().numpy().astype(np.float32),
            'v_req_mps': v_req.detach().cpu().numpy().astype(np.float32),
            'log_prob': joint.detach().cpu().numpy().astype(np.float32),
            'entropy': ent.detach().cpu().numpy().astype(np.float32),
            'value': values,
            'switch_prob': torch.sigmoid(logits).detach().cpu().numpy().astype(np.float32),
            # Observation-only outputs (no sampling/RNG change): fast policy
            # exploration noise parameter and deterministic mean target.
            'log_std': log_std.detach().cpu().numpy().astype(np.float32),
            'noise_std': torch.exp(log_std).detach().cpu().numpy().astype(np.float32),
            'mu': mu.detach().cpu().numpy().astype(np.float32),
        }

    def select_follower(self, obs_vec, ti: int, deterministic: bool = False) -> Dict:
        """Sample one follower's action (used by the column-order env hook)."""
        out = self.act(np.asarray(obs_vec, dtype=np.float32).reshape(1, -1),
                       deterministic=deterministic)
        return {k: (v[0] if isinstance(v, np.ndarray) and v.ndim >= 1 and len(v) == 1 else v)
                for k, v in out.items()}

    # ------------------------------------------------------------------
    def store_transition(self, obs, b, z, reward: float, log_prob,
                         done: bool, value, masks=None):
        obs_arr = np.asarray(obs, dtype=np.float32)
        if obs_arr.ndim == 1:
            obs_arr = obs_arr.reshape(1, -1)
        if obs_arr.ndim != 2 or obs_arr.shape[1] != self.obs_dim \
                or obs_arr.shape[0] != self.num_followers:
            raise ValueError(f'fast transition obs shape {obs_arr.shape} invalid for '
                             f'{self.num_followers} followers')
        b_arr = np.asarray(b, dtype=np.int64).reshape(self.num_followers)
        z_arr = np.asarray(z, dtype=np.float32).reshape(self.num_followers)
        lp_arr = np.asarray(log_prob, dtype=np.float32).reshape(self.num_followers)
        val_arr = np.asarray(value, dtype=np.float32).reshape(self.num_followers)
        if not (np.all(np.isfinite(obs_arr)) and np.all(np.isfinite(z_arr))
                and np.all(np.isfinite(lp_arr)) and np.all(np.isfinite(val_arr))):
            raise ValueError('non-finite fast transition input')
        if masks is None:
            mask_arr = np.ones(self.num_followers, dtype=bool)
        else:
            mask_arr = np.asarray(masks, dtype=bool).reshape(self.num_followers)
        row = (obs_arr.copy(), b_arr.copy(), z_arr.copy(), float(reward),
               lp_arr.copy(), bool(done), val_arr.copy(), mask_arr.copy())
        if self.buffer_states is None:
            self.buffer_states = [row[0]]
            self.buffer_actions = [(row[1], row[2])]
            self.buffer_log_probs = [row[4]]
            self.buffer_rewards = [row[3]]
            self.buffer_dones = [row[5]]
            self.buffer_values = [row[6]]
            self.buffer_masks = [row[7]]
        else:
            self.buffer_states.append(row[0])
            self.buffer_actions.append((row[1], row[2]))
            self.buffer_log_probs.append(row[4])
            self.buffer_rewards.append(row[3])
            self.buffer_dones.append(row[5])
            self.buffer_values.append(row[6])
            self.buffer_masks.append(row[7])

    def compute_gae(self, rewards, values, dones, masks=None):
        rewards = np.asarray(rewards, dtype=np.float64)
        values = np.asarray(values, dtype=np.float64)
        dones = np.asarray(dones, dtype=np.float64)
        if values.ndim == 1:
            values = values[:, None]
        if masks is None:
            masks = np.ones_like(values, dtype=bool)
        else:
            masks = np.asarray(masks, dtype=bool)
            if masks.ndim == 1:
                masks = masks[:, None]
        T, F_count = values.shape
        if masks.shape != (T, F_count):
            raise ValueError('fast masks shape mismatch')
        if rewards.ndim == 0:
            rewards = np.full(T, float(rewards))
        rewards = np.asarray(rewards, dtype=np.float64)
        if rewards.ndim == 1:
            rewards = np.repeat(rewards[:, None], F_count, axis=1)
        if rewards.shape != (T, F_count):
            raise ValueError('fast rewards shape mismatch')
        if dones.ndim == 0:
            dones = np.full(T, float(dones))
        if dones.ndim == 1:
            if dones.shape[0] != T:
                raise ValueError('fast dones length mismatch')
            dones = np.repeat(dones[:, None], F_count, axis=1)
        if dones.shape != (T, F_count):
            raise ValueError('fast dones shape mismatch')
        adv = np.zeros((T, F_count), dtype=np.float64)
        last = np.zeros(F_count, dtype=np.float64)
        next_value = np.zeros(F_count, dtype=np.float64)
        for t in range(T - 1, -1, -1):
            active = masks[t]
            # Invalid rows are masked samples: neither their own value nor
            # reward may guide/recurse into adjacent active rows.
            keep = np.where(active, 1.0 - dones[t], 0.0)
            delta = (rewards[t] + self.gamma * next_value * keep
                     - values[t]) * active
            last = (delta + self.gamma * self.gae_lambda * keep * last) * active
            adv[t] = last
            next_value = np.where(active, values[t], 0.0)
        returns = adv + values
        active = masks
        returns[~active] = values[~active]
        adv[~active] = 0.0
        return adv, returns

    @staticmethod
    def normalize_advantages_by_chain(advantages, dones, masks):
        """Normalize raw GAE per (episode chain, follower) only.

        No statistics cross trajectory or follower-column boundaries.
        """
        adv = np.asarray(advantages, dtype=np.float64).copy()
        masks = np.asarray(masks, dtype=bool)
        dones = np.asarray(dones, dtype=float)
        if adv.ndim == 1:
            adv = adv[:, None]
        if masks.ndim == 1:
            masks = masks[:, None]
        T, F = adv.shape
        dones_arr = np.asarray(dones, dtype=float)
        if dones_arr.ndim == 2:
            if dones_arr.shape != (T, F):
                raise ValueError('fast dones shape mismatch')
            boundaries = [dones_arr[:, f] for f in range(F)]
        else:
            shared = dones_arr.reshape(-1)
            if shared.shape[0] != T:
                raise ValueError('fast dones length mismatch')
            boundaries = [shared] * F
        for f, done_col in enumerate(boundaries):
            done_idx = np.flatnonzero(done_col > 0)
            starts = [0] + list(done_idx + 1)
            ends = list(done_idx + 1) + [T]
            for s, e in zip(starts, ends):
                if e <= s:
                    continue
                sel = s + np.flatnonzero(masks[s:e, f])
                if sel.size >= 2:
                    vals = adv[sel, f]
                    adv[sel, f] = (vals - vals.mean()) / (vals.std() + 1e-8)
        adv[~masks] = 0.0
        return adv

    def update(self) -> Dict[str, float]:
        self._last_update_diag = None
        if self.buffer_states is None:
            return self._zero_stats()
        obs_arr = np.asarray(self.buffer_states, dtype=np.float32)  # [T,F,8]
        T, F_count = obs_arr.shape[0], obs_arr.shape[1]
        if F_count != self.num_followers:
            raise ValueError('fast buffer follower mismatch')
        b_arr = np.stack([a[0] for a in self.buffer_actions], axis=0)
        z_arr = np.stack([a[1] for a in self.buffer_actions], axis=0)
        old_lp = np.asarray(self.buffer_log_probs, dtype=np.float64)
        rewards = np.asarray(self.buffer_rewards, dtype=np.float64)
        dones = np.asarray(self.buffer_dones, dtype=np.float64)
        values = np.asarray(self.buffer_values, dtype=np.float64)
        masks = np.asarray(self.buffer_masks, dtype=bool)
        active_count = int(masks.sum())
        if active_count < self.batch_size:
            logger.info('[fast update 跳过] active samples %d < batch_size %d; keep buffer',
                        active_count, self.batch_size)
            return self._zero_stats()
        for arr in (obs_arr, b_arr, z_arr, old_lp, rewards, dones, values, masks):
            if not np.all(np.isfinite(arr)):
                logger.warning('fast buffer contains non-finite values; skip update and clear')
                self._clear_buffer()
                return self._zero_stats()
        self.reward_rms.update(rewards)
        tall_adv, tall_returns = self.compute_gae(rewards, values, dones, masks)
        advantages = self.normalize_advantages_by_chain(tall_adv, dones, masks)
        returns = tall_returns
        if not (np.all(np.isfinite(advantages)) and np.all(np.isfinite(returns))):
            logger.warning('fast GAE non-finite; skip update and clear')
            self._clear_buffer()
            return self._zero_stats()
        returns_clip = np.clip(returns, -2e5, 2e5)
        probe_vn_before = (float(self.value_norm.mean), float(self.value_norm.std))
        self.value_norm.update(returns_clip[masks])
        returns_norm = self.value_norm.normalize(returns_clip)

        flat_obs = obs_arr.reshape(T * F_count, self.obs_dim)
        flat_b = b_arr.reshape(T * F_count)
        flat_z = z_arr.reshape(T * F_count)
        flat_old_lp = torch.as_tensor(old_lp.reshape(T * F_count), dtype=torch.float32,
                                      device=self.device)
        flat_adv = torch.as_tensor(advantages.reshape(T * F_count), dtype=torch.float32,
                                   device=self.device)
        flat_ret = torch.as_tensor(returns_norm.reshape(T * F_count), dtype=torch.float32,
                                   device=self.device)
        flat_mask_np = masks.reshape(T * F_count)
        flat_mask = torch.as_tensor(flat_mask_np, dtype=torch.bool, device=self.device)
        flat_obs_t = torch.as_tensor(flat_obs, dtype=torch.float32, device=self.device)
        flat_b_t = torch.as_tensor(flat_b, dtype=torch.float32, device=self.device)
        flat_z_t = torch.as_tensor(flat_z, dtype=torch.float32, device=self.device)

        total_policy_loss = 0.0
        total_value_loss = 0.0
        total_entropy = 0.0
        total_grad_norm = 0.0
        total_true_loss = 0.0
        sum_approx_kl = 0.0
        approx_kl = 0.0
        steps = 0
        N = T * F_count
        for epoch in range(self.epochs):
            perm = self._np_rng.permutation(N)
            for start in range(0, N, max(1, self.batch_size)):
                idx = perm[start:start + self.batch_size]
                idx_t = torch.as_tensor(idx, dtype=torch.long, device=self.device)
                m = flat_mask[idx_t]
                if not m.any():
                    continue
                obs_b = flat_obs_t[idx_t]
                b_b = flat_b_t[idx_t]
                z_b = flat_z_t[idx_t]
                logits, mu, log_std = self.policy(obs_b)
                if not (torch.isfinite(logits).all() and torch.isfinite(mu).all()
                        and torch.isfinite(log_std).all()):
                    logger.warning('fast policy output non-finite; skip update')
                    self.optimizer.zero_grad()
                    self._clear_buffer()
                    return self._zero_stats()
                new_lp, ent, _target, _eb, _hx = self._joint_log_prob_and_entropy(
                    logits, mu, log_std, b_b, z_b)
                old_lp_b = flat_old_lp[idx_t]
                ratio = torch.exp(new_lp - old_lp_b)
                adv_b = flat_adv[idx_t]
                surr1 = ratio * adv_b
                surr2 = torch.clamp(ratio, 1.0 - self.clip_epsilon,
                                    1.0 + self.clip_epsilon) * adv_b
                policy_loss = -torch.min(surr1, surr2)[m].mean()
                entropy_mean = ent[m].mean()
                new_val = self.value(obs_b)
                ret_b = flat_ret[idx_t]
                value_loss = 0.5 * ((new_val[m] - ret_b[m]) ** 2).mean()
                total_loss = (policy_loss + self.value_coef * value_loss
                              - self.entropy_coef * entropy_mean)
                if not torch.isfinite(total_loss):
                    logger.warning('fast total loss non-finite; skip update')
                    self.optimizer.zero_grad()
                    self._clear_buffer()
                    return self._zero_stats()
                self.optimizer.zero_grad()
                total_loss.backward()
                if not all(p.grad is None or torch.isfinite(p.grad).all()
                           for p in list(self.policy.parameters())
                           + list(self.value.parameters())):
                    logger.warning('fast gradient non-finite; skip update')
                    self.optimizer.zero_grad()
                    self._clear_buffer()
                    return self._zero_stats()
                torch.nn.utils.clip_grad_norm_(self.value.parameters(),
                                               self.max_grad_norm * 0.5)
                gn = torch.nn.utils.clip_grad_norm_(
                    list(self.policy.parameters()) + list(self.value.parameters()),
                    self.max_grad_norm)
                self.optimizer.step()
                total_policy_loss += float(policy_loss.item())
                total_value_loss += float(value_loss.item())
                total_entropy += float(entropy_mean.item())
                total_grad_norm += float(gn.item())
                total_true_loss += float(total_loss.item())
                approx_kl = float((old_lp_b[m] - new_lp[m]).mean().item())
                sum_approx_kl += approx_kl
                steps += 1
            if approx_kl > self.target_kl * 1.2:
                break
        if self._probe_capture:
            # Observation-only snapshot before buffer clear; no RNG/state change.
            self._last_update_diag = {
                'obs': np.asarray(obs_arr, dtype=np.float32).copy(),
                'b': np.asarray(b_arr, dtype=np.int64).copy(),
                'z': np.asarray(z_arr, dtype=np.float32).copy(),
                'log_prob_old': np.asarray(old_lp, dtype=np.float32).copy(),
                'value_denorm': np.asarray(values, dtype=np.float64).copy(),
                'value_raw': np.asarray(
                    (np.asarray(values, dtype=np.float64) - probe_vn_before[0])
                    / (probe_vn_before[1] + self.value_norm.eps),
                    dtype=np.float64).copy(),
                'reward': np.asarray(rewards, dtype=np.float64).copy(),
                'done': np.asarray(dones, dtype=np.float64).copy(),
                'mask': np.asarray(masks, dtype=bool).copy(),
                'gae_raw': np.asarray(tall_adv, dtype=np.float64).copy(),
                'return_target': np.asarray(tall_returns, dtype=np.float64).copy(),
                'return_target_clipped': np.asarray(returns_clip, dtype=np.float64).copy(),
                'advantage_normalized': np.asarray(advantages, dtype=np.float64).copy(),
                'return_norm_target': np.asarray(returns_norm, dtype=np.float64).copy(),
                'value_norm_mean_before': probe_vn_before[0],
                'value_norm_std_before': probe_vn_before[1],
                'value_norm_mean_after': float(self.value_norm.mean),
                'value_norm_std_after': float(self.value_norm.std),
                'value_norm_count_after': float(self.value_norm.count),
                'reward_rms_mean_after': float(self.reward_rms.mean),
                'reward_rms_var_after': float(self.reward_rms.var),
                'reward_rms_count_after': float(self.reward_rms.count),
                'optimizer_steps': int(steps),
                'approx_kl': float(approx_kl),
                'approx_kl_mean': float(sum_approx_kl / max(steps, 1)),
                'fast_switch_rate': float(
                    (flat_mask_np & (b_arr.reshape(T * F_count) != 0)).sum()
                    / max(int(masks.sum()), 1)),
                'fast_active_fraction': float(int(masks.sum()) / max(T * F_count, 1)),
            }
        self.training_step += 1
        self._clear_buffer()
        nsteps = max(steps, 1)
        nonzero_b = flat_mask_np & (flat_b != 0)
        active = max(active_count, 1)
        return {
            'total_loss': (total_policy_loss + total_value_loss) / nsteps,
            'policy_loss': total_policy_loss / nsteps,
            'value_loss': total_value_loss / nsteps,
            'entropy': total_entropy / nsteps,
            'grad_norm': total_grad_norm / nsteps,
            'approx_kl': approx_kl,
            'approx_kl_mean': sum_approx_kl / nsteps,
            'value_norm_mean': float(self.value_norm.mean),
            'value_norm_std': float(self.value_norm.std),
            'fast_switch_rate': float(nonzero_b.sum() / active),
            'fast_active_fraction': float(active_count / max(N, 1)),
            # True optimized objective: mean over actual optimizer steps of
            # policy_loss + value_coef * value_loss - entropy_coef * entropy.
            # Legacy 'total_loss' above is kept unchanged for compatibility.
            'true_objective': total_true_loss / nsteps,
            'optimizer_steps': float(steps),
            'update_applied': 1.0,
        }

    def _zero_stats(self) -> Dict[str, float]:
        return {k: 0.0 for k in self._zero_stats_keys}

    def _clear_buffer(self):
        self.buffer_states = None
        self.buffer_actions = None
        self.buffer_log_probs = None
        self.buffer_rewards = None
        self.buffer_dones = None
        self.buffer_values = None
        self.buffer_masks = None

    # ------------------------------------------------------------------
    _FAST_WEIGHTS_ONLY_STRIP = frozenset({
        'fast_optimizer_state_dict', 'fast_training_step',
        'fast_value_norm_mean', 'fast_value_norm_std',
        'fast_value_norm_count', 'fast_reward_rms_mean', 'fast_reward_rms_var',
        'fast_reward_rms_count', 'fast_torch_rng_state', 'fast_np_rng_state',
    })

    def load(self, path: str, weights_only: bool = False) -> dict:
        ckpt = torch.load(path, map_location=self.device, weights_only=False)
        if weights_only:
            ckpt = {k: v for k, v in ckpt.items()
                    if k not in self._FAST_WEIGHTS_ONLY_STRIP}
        self._restore_checkpoint(ckpt, weights_only=weights_only)
        return ckpt

    def _checkpoint_payload(self) -> dict:
        input_std = self.require_input_standardization()
        return {
            'model_signature': {
                'kind': 'fast_chase', 'schema': FAST_CHASE_SCHEMA_VERSION,
                'obs_dim': self.obs_dim, 'num_followers': self.num_followers,
                'obs_fields': list(self.obs_fields),
                'v_min': self.v_min, 'v_max': self.v_max,
                'gamma': self.gamma, 'gae_lambda': self.gae_lambda,
                'decision_interval': self.decision_interval,
                'physics_dt': self.physics_dt,
                'entropy_method': self.entropy_method,
                'entropy_quadrature_nodes': self.entropy_quadrature_nodes,
                'rng_seed': self.rng_seed,
                'input_standardization': input_std,
            },
            'fast_policy_state_dict': self.policy.state_dict(),
            'fast_value_state_dict': self.value.state_dict(),
            'fast_optimizer_state_dict': self.optimizer.state_dict(),
            'fast_training_step': self.training_step,
            'fast_value_norm_mean': self.value_norm.mean,
            'fast_value_norm_std': self.value_norm.std,
            'fast_value_norm_count': self.value_norm.count,
            'fast_reward_rms_mean': self.reward_rms.mean,
            'fast_reward_rms_var': self.reward_rms.var,
            'fast_reward_rms_count': self.reward_rms.count,
            'fast_torch_rng_state': self._rng.get_state(),
            'fast_np_rng_state': self._np_rng.get_state(),
        }

    def _validate_checkpoint(self, checkpoint: dict, *,
                             weights_only: bool = False,
                             require_complete: bool = None) -> None:
        """Validate all required fast checkpoint fields before any mutation."""
        if require_complete is None:
            require_complete = not bool(weights_only)
        if not isinstance(checkpoint, dict):
            raise ValueError('fast checkpoint payload must be a dict')
        for key in ('model_signature', 'fast_policy_state_dict',
                    'fast_value_state_dict'):
            if key not in checkpoint:
                raise ValueError(f'FastChaseAgent checkpoint missing required field {key}')
        sig = checkpoint.get('model_signature')
        if not isinstance(sig, dict):
            raise ValueError('FastChaseAgent checkpoint model_signature must be a dict')
        expected = {'kind': 'fast_chase', 'schema': FAST_CHASE_SCHEMA_VERSION,
                    'obs_dim': self.obs_dim, 'num_followers': self.num_followers}
        for k, v in expected.items():
            if k not in sig:
                raise ValueError(f'FastChaseAgent checkpoint missing signature field {k}')
            if sig.get(k) != v:
                raise ValueError(f'FastChaseAgent checkpoint mismatch {k}: {sig.get(k)} != {v}')
        sig_fields = sig.get('obs_fields')
        if sig_fields is None or list(sig_fields) != list(self.obs_fields):
            raise ValueError('FastChaseAgent checkpoint observation fields mismatch')
        if 'v_min' not in sig or 'v_max' not in sig:
            raise ValueError('FastChaseAgent checkpoint missing speed-band signature')
        try:
            vmin_s = float(sig['v_min'])
            vmax_s = float(sig['v_max'])
        except (TypeError, ValueError) as exc:
            raise ValueError('FastChaseAgent checkpoint speed band non-numeric') from exc
        if not (np.isfinite(vmin_s) and np.isfinite(vmax_s)):
            raise ValueError('FastChaseAgent checkpoint speed band must be finite')
        if abs(vmin_s - self.v_min) > 1e-3:
            raise ValueError('FastChaseAgent checkpoint v_min mismatch')
        if abs(vmax_s - self.v_max) > 1e-3:
            raise ValueError('FastChaseAgent checkpoint v_max mismatch')
        sig_entropy = sig.get('entropy_method')
        if sig_entropy is None or sig_entropy != self.entropy_method:
            raise ValueError('FastChaseAgent checkpoint entropy method mismatch')
        raw_input_std = sig.get('input_standardization')
        if raw_input_std is None:
            raise ValueError(
                'FastChaseAgent checkpoint missing input_standardization metadata')
        std_meta = validate_fast_chase_input_std_metadata(
            raw_input_std, expected_obs_dim=self.obs_dim)
        if getattr(self.policy, '_input_norm_ready', False):
            # Reject a conflicting valid statistic before any state mutation,
            # including before a composite parent restores slow weights.
            self.policy.assert_input_standardization_compatible(std_meta)
        policy_state = checkpoint['fast_policy_state_dict']
        value_state = checkpoint['fast_value_state_dict']
        if not isinstance(policy_state, dict) or not isinstance(value_state, dict):
            raise ValueError('FastChaseAgent policy/value states must be dicts')
        for label, module, state in (
            ('policy', self.policy, policy_state),
            ('value', self.value, value_state),
        ):
            current = module.state_dict()
            if set(current.keys()) != set(state.keys()):
                raise ValueError(f'FastChaseAgent checkpoint {label} state keys mismatch')
            for key, ref in current.items():
                val = state[key]
                if not torch.is_tensor(val):
                    raise ValueError(
                        f'FastChaseAgent checkpoint {label}.{key} must be a tensor')
                if tuple(val.shape) != tuple(ref.shape):
                    raise ValueError(
                        f'FastChaseAgent checkpoint {label}.{key} shape mismatch')
            validate_state_dict_finite(
                state, f'FastChaseAgent checkpoint {label} state')
        validate_fast_chase_input_std_state(
            policy_state, std_meta, expected_obs_dim=self.obs_dim)
        if require_complete and not weights_only:
            required = (
                'fast_optimizer_state_dict', 'fast_training_step',
                'fast_value_norm_mean', 'fast_value_norm_std',
                'fast_value_norm_count', 'fast_reward_rms_mean',
                'fast_reward_rms_var', 'fast_reward_rms_count',
                'fast_torch_rng_state', 'fast_np_rng_state',
            )
            missing = [k for k in required if k not in checkpoint]
            if missing:
                raise ValueError(
                    f'FastChaseAgent complete checkpoint missing fields: {missing}')
            validate_adam_state_dict(
                checkpoint['fast_optimizer_state_dict'], self.optimizer,
                list(self.policy.parameters()) + list(self.value.parameters()),
                'fast_optimizer_state_dict')
            for key in ('fast_value_norm_mean', 'fast_value_norm_std',
                        'fast_reward_rms_mean', 'fast_reward_rms_var'):
                try:
                    val = float(checkpoint[key])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f'{key} must be numeric') from exc
                if not np.isfinite(val):
                    raise ValueError(f'{key} must be finite')
            for key in ('fast_training_step', 'fast_value_norm_count',
                        'fast_reward_rms_count'):
                try:
                    int(checkpoint[key])
                except (TypeError, ValueError) as exc:
                    raise ValueError(f'{key} must be an integer') from exc
            validate_torch_rng_state(
                checkpoint['fast_torch_rng_state'], 'fast_torch_rng_state')
            validate_np_rng_state(
                checkpoint['fast_np_rng_state'], 'fast_np_rng_state')
        elif not weights_only:
            if any(k in checkpoint for k in ('fast_value_norm_mean',
                                             'fast_value_norm_std')):
                if not all(k in checkpoint for k in ('fast_value_norm_mean',
                                                     'fast_value_norm_std')):
                    raise ValueError('FastChaseAgent checkpoint has incomplete value_norm fields')
                for key in ('fast_value_norm_mean', 'fast_value_norm_std'):
                    try:
                        val = float(checkpoint[key])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f'{key} must be numeric') from exc
                    if not np.isfinite(val):
                        raise ValueError(f'{key} must be finite')
            for key in ('fast_training_step', 'fast_value_norm_count',
                        'fast_reward_rms_count'):
                if key in checkpoint:
                    try:
                        int(checkpoint[key])
                    except (TypeError, ValueError) as exc:
                        raise ValueError(f'{key} must be an integer') from exc
            if 'fast_optimizer_state_dict' in checkpoint:
                validate_adam_state_dict(
                    checkpoint['fast_optimizer_state_dict'], self.optimizer,
                    list(self.policy.parameters()) + list(self.value.parameters()),
                    'fast_optimizer_state_dict')
            if 'fast_torch_rng_state' in checkpoint:
                validate_torch_rng_state(
                    checkpoint['fast_torch_rng_state'], 'fast_torch_rng_state')
            if 'fast_np_rng_state' in checkpoint:
                validate_np_rng_state(
                    checkpoint['fast_np_rng_state'], 'fast_np_rng_state')

    def _restore_checkpoint(self, checkpoint: dict, *,
                            weights_only: bool = False) -> None:
        self._validate_checkpoint(checkpoint, weights_only=weights_only)
        std_meta = checkpoint['model_signature']['input_standardization']
        self.policy.load_state_dict(checkpoint['fast_policy_state_dict'])
        self.value.load_state_dict(checkpoint['fast_value_state_dict'])
        self.policy.set_input_standardization(std_meta)
        if weights_only:
            self.training_step = 0
            return
        if 'fast_optimizer_state_dict' in checkpoint:
            self.optimizer.load_state_dict(checkpoint['fast_optimizer_state_dict'])
        self.training_step = int(checkpoint.get('fast_training_step', 0))
        if 'fast_value_norm_mean' in checkpoint:
            self.value_norm.mean = checkpoint['fast_value_norm_mean']
            self.value_norm.std = checkpoint['fast_value_norm_std']
            self.value_norm.count = checkpoint.get('fast_value_norm_count', 0)
        if 'fast_reward_rms_mean' in checkpoint:
            self.reward_rms.mean = checkpoint['fast_reward_rms_mean']
            self.reward_rms.var = checkpoint['fast_reward_rms_var']
            self.reward_rms.count = checkpoint.get('fast_reward_rms_count', 0)
        if 'fast_torch_rng_state' in checkpoint:
            # 私有生成器始终在 CPU；校验与写入使用同一份 CPU 字节克隆。
            st = validate_torch_rng_state(
                checkpoint['fast_torch_rng_state'], 'fast_torch_rng_state')
            self._rng.set_state(st)
        if 'fast_np_rng_state' in checkpoint:
            self._np_rng.set_state(validate_np_rng_state(
                checkpoint['fast_np_rng_state'], 'fast_np_rng_state'))
