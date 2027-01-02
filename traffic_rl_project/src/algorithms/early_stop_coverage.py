"""Snapshot-local statistics for the stage 1a early-stop comparison.

This module does not select a stopping rule or initiate training.  The caller
must supply the final minibatch's existing forward result before its update.
"""

import random

import numpy as np
import torch


def snapshot_statistics(old_log_probs, indices, batch_size, last_new_log_probs,
                        evaluate_log_probs):
    """Return final-minibatch and whole-buffer means at one policy snapshot.

    ``evaluate_log_probs`` receives indices for each preceding minibatch and
    must evaluate them without changing the policy.  The final minibatch uses
    the already-computed forward result, avoiding a second forward for C.
    Every decision-agent element has equal weight, including a short final
    minibatch.  An extra forward that consumes random state is rejected.
    """
    if old_log_probs.ndim != 2 or len(indices) != len(old_log_probs):
        raise ValueError('expected one index per decision and 2-D log probabilities')
    if batch_size <= 0 or not len(indices):
        raise ValueError('batch size and decision count must be positive')
    last_start = ((len(indices) - 1) // batch_size) * batch_size
    last_indices = indices[last_start:]
    last_old = old_log_probs[last_indices]
    if last_new_log_probs.shape != last_old.shape:
        raise ValueError('final minibatch log probability shape mismatch')
    python_rng = random.getstate()
    numpy_rng = np.random.get_state()
    torch_rng = torch.get_rng_state()
    cuda_rng = torch.cuda.get_rng_state_all() if torch.cuda.is_initialized() else None
    with torch.no_grad():
        differences = []
        for start in range(0, last_start, batch_size):
            chunk = indices[start:start + batch_size]
            old = old_log_probs[chunk]
            new = evaluate_log_probs(chunk)
            if new.shape != old.shape:
                raise ValueError('minibatch log probability shape mismatch')
            differences.append((old - new).reshape(-1))
        last_difference = last_old - last_new_log_probs.detach()
        differences.append(last_difference.reshape(-1))
        all_differences = torch.cat(differences)
        if not torch.isfinite(all_differences).all():
            raise ValueError('non-finite log probability difference')
        last_mean = last_difference.mean().item()
        whole_mean = all_differences.mean().item()
    numpy_after = np.random.get_state()
    cuda_after = torch.cuda.get_rng_state_all() if cuda_rng is not None else None
    if (random.getstate() != python_rng
            or numpy_after[0] != numpy_rng[0]
            or not np.array_equal(numpy_after[1], numpy_rng[1])
            or numpy_after[2:] != numpy_rng[2:]
            or not torch.equal(torch_rng, torch.get_rng_state())
            or (cuda_rng is not None and (
                len(cuda_rng) != len(cuda_after)
                or any(not torch.equal(before, after)
                       for before, after in zip(cuda_rng, cuda_after))))):
        raise RuntimeError('extra forward changed random state')
    return last_mean, whole_mean
