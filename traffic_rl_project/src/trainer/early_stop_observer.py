"""Fail-closed per-epoch evidence for the local early-stop comparison.

This observer is not a launcher and does not authorize or start training.
Its caller must supply fresh paths and ensure the C run completed before E.
"""

import hashlib
import json
import math
import os
import random
import struct
from pathlib import Path

import numpy as np
import torch


def _digest_value(digest, value):
    """Hash nested training state with explicit type and length boundaries."""
    if torch.is_tensor(value):
        value = value.detach().cpu().contiguous().numpy()
    if isinstance(value, np.ndarray):
        if value.dtype.hasobject:
            raise TypeError('object arrays are not supported in snapshots')
        array = np.ascontiguousarray(value)
        _digest_value(digest, ('array', array.dtype.str, array.shape))
        data = array.tobytes()
        digest.update(struct.pack('>Q', len(data)))
        digest.update(data)
    elif isinstance(value, np.generic):
        _digest_value(digest, np.asarray(value))
    elif isinstance(value, dict):
        digest.update(b'd')
        keys = sorted(value, key=lambda item: (type(item).__name__, repr(item)))
        _digest_value(digest, len(keys))
        for key in keys:
            _digest_value(digest, key)
            _digest_value(digest, value[key])
    elif isinstance(value, (list, tuple)):
        digest.update(b'l' if isinstance(value, list) else b't')
        _digest_value(digest, len(value))
        for item in value:
            _digest_value(digest, item)
    elif value is None or isinstance(value, (str, int, float, bool)):
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                             separators=(',', ':')).encode('utf-8')
        digest.update(type(value).__name__.encode('ascii') + b':')
        digest.update(struct.pack('>Q', len(encoded)))
        digest.update(encoded)
    else:
        raise TypeError(f'unsupported snapshot type: {type(value).__name__}')


def _snapshot_digest(agent, indices, states, actions, old_log_probs):
    state = {
        'policy': agent.policy.state_dict(),
        'value': agent.value.state_dict(),
        'optimizer': agent.optimizer.state_dict(),
        'value_norm': vars(agent.value_norm),
        'reward_rms': vars(agent.reward_rms),
        'training_step': agent.training_step,
        'indices': indices,
        'states': states,
        'actions': actions,
        'old_log_probs': old_log_probs,
        'rewards': agent.buffer_rewards,
        'dones': agent.buffer_dones,
        'values': agent.buffer_values,
        'terms': agent.buffer_terms,
        'python_rng': random.getstate(),
        'numpy_rng': np.random.get_state(),
        'torch_rng': torch.get_rng_state(),
        'cuda_rng': (torch.cuda.get_rng_state_all()
                     if torch.cuda.is_initialized() else None),
    }
    digest = hashlib.sha256()
    _digest_value(digest, state)
    return digest.hexdigest()


class EarlyStopObserver:
    """Record C or check E against C until their first differing decision."""

    def __init__(self, arm, output, control=None):
        if arm not in ('C', 'E'):
            raise ValueError('arm must be C or E')
        if (arm == 'E') != (control is not None):
            raise ValueError('E requires a control journal; C must not have one')
        self.arm = arm
        self.output = Path(output)
        self.reference = []
        if control is not None:
            with Path(control).open(encoding='utf-8') as stream:
                self.reference = [json.loads(line) for line in stream if line.strip()]
            if not self.reference:
                raise ValueError('empty control journal')
        self.stream = self.output.open('x', encoding='utf-8')
        self.pending = None
        self.compared = 0
        self.diverged = False

    def before_last_step(self, *, agent, epoch, indices, states, actions,
                         old_log_probs, last_mean, full_mean, optimizer_steps):
        if self.pending is not None:
            raise RuntimeError('previous epoch was not completed')
        if agent.early_stop_coverage != ('last' if self.arm == 'C' else 'full'):
            raise RuntimeError('arm uses wrong early-stop coverage')
        if not math.isfinite(last_mean) or not math.isfinite(full_mean):
            raise RuntimeError('non-finite stopping statistic')
        record = {
            'update': int(agent.training_step), 'epoch': int(epoch),
            'snapshot_sha256': _snapshot_digest(
                agent, indices, states, actions, old_log_probs),
            'last_mean': last_mean, 'full_mean': full_mean,
            'steps_before_last': int(optimizer_steps),
            'near_boundary': any(0.0119 <= value <= 0.0121
                                 for value in (last_mean, full_mean)),
        }
        if self.arm == 'E' and not self.diverged:
            if self.compared >= len(self.reference):
                raise RuntimeError('control journal exhausted before divergence')
            reference = self.reference[self.compared]
            for key in ('update', 'epoch', 'snapshot_sha256', 'last_mean',
                        'full_mean', 'steps_before_last'):
                if record[key] != reference.get(key):
                    raise RuntimeError(f'control snapshot mismatch: {key}')
        self.pending = record

    def after_epoch(self, *, agent, epoch, last_mean, full_mean, selected_mean,
                    stop, optimizer_steps):
        record = self.pending
        if (record is None or record['epoch'] != epoch
                or record['last_mean'] != last_mean or record['full_mean'] != full_mean):
            raise RuntimeError('missing or inconsistent pre-update snapshot')
        selected = last_mean if self.arm == 'C' else full_mean
        if selected_mean != selected or stop != (selected > agent.target_kl * 1.2):
            raise RuntimeError('early-stop decision does not match selected statistic')
        if optimizer_steps != record['steps_before_last'] + 1:
            raise RuntimeError('last minibatch update was not completed exactly once')
        record.update(arm=self.arm, selected_mean=selected_mean, stop=bool(stop),
                      optimizer_steps=int(optimizer_steps),
                      compared_to_control=self.arm == 'E' and not self.diverged)
        if record['compared_to_control']:
            ref = self.reference[self.compared]
            if ref.get('arm') != 'C' or ref.get('stop') != (
                    ref['last_mean'] > agent.target_kl * 1.2):
                raise RuntimeError('control decision is invalid')
            record['control_stop'] = ref['stop']
            record['decision_differs'] = ref['stop'] != bool(stop)
            self.compared += 1
            if record['decision_differs']:
                self.diverged = True
        self.stream.write(json.dumps(record, allow_nan=False, sort_keys=True) + '\n')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.pending = None

    def close(self):
        self.stream.close()
        if self.pending is not None:
            raise RuntimeError('last epoch did not complete')
