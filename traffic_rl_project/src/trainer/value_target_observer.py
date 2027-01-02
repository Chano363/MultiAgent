"""Read-only allocation/update accounting for the bounded C/V comparison."""
import copy
import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np
import torch

from src.trainer.early_stop_observer import _digest_value, _snapshot_digest


def digest(value):
    result = hashlib.sha256()
    _digest_value(result, value)
    return result.hexdigest()


def training_state(agent):
    return digest({
        'checkpoint': agent._checkpoint_payload(),
        'reward_rms': vars(agent.reward_rms),
        'value_norm': vars(agent.value_norm),
    })


class ValueTargetObserver:
    """Keep the last-minibatch rule, without the old early-stop treatment."""

    def __init__(self, arm, output, control=None):
        if arm not in ('C', 'V') or (arm == 'V') != (control is not None):
            raise ValueError('C/V observer requires the matching control path')
        self.arm = arm
        self.path = Path(output)
        self.stream = self.path.open('x', encoding='utf-8')
        self.reference = {}
        if control is not None:
            for line in Path(control).read_text(encoding='utf-8').splitlines():
                row = json.loads(line)
                self.reference[(row['event'], row['update'], row.get('step', 0))] = row
            if not self.reference:
                raise ValueError('empty allocation control journal')
        self.pending = None
        self.first_differences = {}
        self.target_diverged = False
        self.probe = None
        self.step_context = None
        self.update_count = 0
        self.exercised_updates = 0

    def emit(self, event, agent, **fields):
        row = dict(event=event, update=int(agent.training_step), arm=self.arm, **fields)
        self.stream.write(json.dumps(row, sort_keys=True, allow_nan=False) + '\n')
        self.stream.flush()
        os.fsync(self.stream.fileno())
        return row

    def compare(self, row, keys):
        if self.arm != 'V':
            return
        reference = self.reference.get((row['event'], row['update'], row.get('step', 0)))
        for key in keys:
            if reference is not None and row[key] != reference[key]:
                self.first_differences.setdefault(key, {
                    'update': row['update'], 'step': row.get('step', 0),
                    'event': row['event'], 'control': reference[key],
                    'candidate': row[key],
                    'same_input_required_before_target_divergence': not self.target_diverged,
                })
        if row['event'] == 'input' and not self.target_diverged:
            if reference is None or any(row[k] != reference[k] for k in keys):
                raise RuntimeError('allocation input/state mismatch before target divergence')

    def begin_update(self, agent, states, actions, old_log_probs):
        expected = 'legacy' if self.arm == 'C' else 'conserve_total'
        if (agent.value_target_allocation != expected or agent.early_stop_coverage != 'last'
                or agent.num_drones != 3):
            raise RuntimeError('wrong allocation selector, coverage or value-head count')
        if self.probe is None:
            self.probe = states[:4].detach().clone()
        self.prior_norm = copy.deepcopy(agent.value_norm)
        row = self.emit('input', agent, input_sha256=_snapshot_digest(
            agent, np.arange(len(states)), states, actions, old_log_probs))
        self.compare(row, ('input_sha256',))

    def targets_ready(self, agent, raw, advantage, normalized, values, dones):
        # Recompute the base independently of the corrected-target tensor.
        gae = []
        last = 0
        rewards = np.asarray(agent.buffer_rewards)
        for t in reversed(range(len(rewards))):
            following = 0 if t == len(rewards) - 1 else values[t + 1]
            delta = rewards[t] + agent.gamma * following * (1 - dones[t]) - values[t]
            last = delta + agent.gamma * agent.gae_lambda * (1 - dones[t]) * last
            gae.insert(0, last)
        base = np.clip(np.asarray(gae) + values, -200000, 200000)
        cuts = np.flatnonzero(dones > 0) + 1
        segments = [(s, e) for s, e in zip(np.r_[0, cuts], np.r_[cuts, len(base)])
                    if e - s >= 4]
        totals = np.asarray([base[s:e].sum() for s, e in segments])
        q = float(np.quantile(totals, .02)) if len(segments) >= 4 else None
        report = []
        trigger = np.zeros(raw.shape, dtype=bool)
        legacy = base.copy()
        for s, e in segments:
            delta = max(q - float(base[s:e].sum()), 0.) if q is not None else 0.
            columns = raw.shape[1] if raw.ndim == 2 else 1
            divisor = columns if self.arm == 'V' else 1
            expected = base[s:e] + delta / ((e - s) * divisor)
            if expected.tobytes() != raw[s:e].tobytes():
                raise RuntimeError('runtime target does not match selected formula')
            mass_expected = delta * (1 if self.arm == 'V' else columns)
            k = 2 * expected.size + 8
            eps = np.finfo(np.float64).eps
            bound = k * eps / (1 - k * eps) * (
                np.abs(base[s:e]).sum() + np.abs(raw[s:e]).sum() + abs(mass_expected))
            residual = float((raw[s:e] - base[s:e]).sum() - mass_expected)
            if abs(residual) > bound:
                raise RuntimeError('runtime correction mass violates rounding bound')
            trigger[s:e] = delta > 0
            if delta > 0:
                legacy[s:e] += delta / (e - s)
            report.append(dict(start=int(s), end=int(e), delta=delta,
                               mass_expected=mass_expected, residual=residual,
                               rounding_bound=float(bound)))
        filename = self.path.parent / f'allocation_targets_{agent.training_step + 1:02d}.npz'
        with filename.open('xb') as stream:
            np.savez_compressed(stream, base=base, target=raw,
                                fitting=normalized.detach().cpu().numpy(),
                                advantage=advantage.detach().cpu().numpy(), dones=dones,
                                probe=self.probe.detach().cpu().numpy())
        if self.arm == 'V':
            alternate = copy.deepcopy(self.prior_norm)
            alternate.update(legacy)
            legacy_fitting = alternate.normalize(legacy).astype(np.float32)
            representable = normalized.detach().cpu().numpy() != legacy_fitting
        else:
            representable = trigger.copy()
        self.trigger = trigger & representable
        self.used_triggered = False
        self.had_trigger = bool(trigger.any())
        row = self.emit(
            'targets', agent, raw_target_sha256=digest(raw),
            fitting_target_sha256=digest(normalized), advantage_sha256=digest(advantage),
            raw_dtype=str(raw.dtype), fitting_dtype=str(normalized.dtype),
            raw_changed_elements=int(np.count_nonzero(raw != base)),
            representable_triggered_elements=int(self.trigger.sum()),
            segments=report, eligible_count=len(segments), done_count=int((dones > 0).sum()),
            value_norm=dict(mean=float(agent.value_norm.mean),
                            std=float(agent.value_norm.std), count=float(agent.value_norm.count)))
        self.compare(row, ('raw_target_sha256', 'fitting_target_sha256', 'advantage_sha256'))
        if self.arm == 'V' and 'raw_target_sha256' in self.first_differences:
            self.target_diverged = True

    def before_optimizer(self, agent, step, indices, fitting):
        if self.step_context is not None:
            raise RuntimeError('previous optimizer update was not recorded')
        self.step_context = {
            'step': step, 'indices': digest(indices), 'fitting_used': digest(fitting),
            'gradient_stage': 'after value-specific and joint gradient clipping',
            'triggered_elements_used': int(self.trigger[indices].sum()),
            'policy_gradient': digest([p.grad for p in agent.policy.parameters()]),
            'value_gradient': digest([p.grad for p in agent.value.parameters()]),
            'policy_before': digest(agent.policy.state_dict()),
            'value_before': digest(agent.value.state_dict()),
        }

    def after_optimizer(self, agent):
        if self.step_context is None:
            raise RuntimeError('optimizer update missing its pre-step record')
        context = self.step_context
        context['policy_after'] = digest(agent.policy.state_dict())
        context['value_after'] = digest(agent.value.state_dict())
        with torch.no_grad():
            # Continuous policy, fixed shared states; no sampling or RNG consumption.
            mean, _ = agent.policy(self.probe.view(-1, agent.obs_per_drone))
            context['deterministic_output'] = digest(mean)
        self.used_triggered |= context['triggered_elements_used'] > 0
        row = self.emit('optimizer', agent, **context)
        self.compare(row, ('policy_gradient', 'value_gradient', 'policy_before',
                           'value_before', 'policy_after', 'value_after',
                           'deterministic_output'))
        self.step_context = None

    def end_update(self, agent, steps):
        self.update_count += 1
        self.exercised_updates += int(self.had_trigger and self.used_triggered and steps > 0)
        self.emit('update_complete', agent, optimizer_steps=steps,
                  triggered_fitting_used=self.used_triggered,
                  exercised_updates=self.exercised_updates)

    def before_last_step(self, *, agent, epoch, indices, states, actions,
                         old_log_probs, last_mean, full_mean, optimizer_steps):
        if self.pending is not None or agent.early_stop_coverage != 'last':
            raise RuntimeError('invalid allocation early-stop state')
        if not all(math.isfinite(x) for x in (last_mean, full_mean)):
            raise RuntimeError('non-finite early-stop statistic')
        self.pending = dict(epoch=epoch, last_mean=last_mean, full_mean=full_mean,
                            steps_before_last=optimizer_steps)

    def after_epoch(self, *, agent, epoch, last_mean, full_mean, selected_mean,
                    stop, optimizer_steps):
        row = self.pending
        if (row is None or row['epoch'] != epoch or row['last_mean'] != last_mean
                or row['full_mean'] != full_mean or selected_mean != last_mean
                or stop != (last_mean > agent.target_kl * 1.2)
                or optimizer_steps != row['steps_before_last'] + 1):
            raise RuntimeError('allocation early-stop decision or step timing mismatch')
        self.emit('epoch', agent, epoch=epoch, selected_mean=selected_mean,
                  last_mean=last_mean, full_mean=full_mean, stop=bool(stop),
                  optimizer_steps=optimizer_steps)
        self.pending = None

    def close(self):
        self.stream.close()
        if self.pending is not None or self.step_context is not None:
            raise RuntimeError('unfinished allocation observation')
        with (self.path.parent / 'allocation_summary.json').open('x', encoding='utf-8') as f:
            json.dump(dict(arm=self.arm, updates=self.update_count,
                           exercised_updates=self.exercised_updates,
                           first_differences=self.first_differences,
                           comparison='same-input enforced until raw-target divergence; '
                                      'later optimizer-index matches are descriptive'),
                      f, indent=2, allow_nan=False)
