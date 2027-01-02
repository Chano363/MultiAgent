"""Fail-closed offline regression: forbid environment and optimization calls."""
import contextlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest
import torch

PROJECT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT))

from src.environments.train_fleet_env import TrainFleetEnv  # noqa: E402
from src.environments.train_env import TrainFormationEnv  # noqa: E402


attempts = []


def forbidden(*args, **kwargs):
    attempts.append('unauthorized stateful call')
    raise AssertionError('offline validation forbids rollout, backward and optimizer steps')


if __name__ == '__main__':
    out = Path(sys.argv[1])
    with contextlib.ExitStack() as stack:
        for cls, method in (
            (torch.optim.Adam, 'step'), (torch.optim.SGD, 'step'),
            (torch.Tensor, 'backward'), (TrainFleetEnv, 'step'),
            (TrainFleetEnv, 'reset'), (TrainFormationEnv, 'step'),
            (TrainFormationEnv, 'reset')):
            stack.enter_context(patch.object(cls, method, forbidden))
        stack.enter_context(patch('torch.autograd.backward', forbidden))
        with (out / 'offline_pytest.log').open('x', encoding='utf-8') as log:
            with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
                rc = pytest.main([
                    'tests/test_value_target_allocation.py',
                    'tests/test_checkpoint_protocol.py',
                    'tests/test_checkpoint_numerics.py',
                    '-o', 'addopts=', '-q',
                    f'--junitxml={out / "offline_pytest.xml"}'])
    result = dict(exit_code=int(rc), forbidden_call_attempts=attempts,
                  optimizer_step=0, backward=0, environment_step=0,
                  passed=int(rc) == 0 and not attempts,
                  excluded='test_resume.py: legacy fixtures populate Adam by actual steps')
    with (out / 'offline_pytest_receipt.json').open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
    print(json.dumps(result, indent=2))
    sys.exit(0 if result['passed'] else 1)
