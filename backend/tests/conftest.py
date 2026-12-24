import asyncio
import os

import pytest

from live_guard import UnsafeEnvironment, check_environment, prepare_environment


# Prima di qualunque import dell'app, che altrimenti leggerebbe backend/.env.
prepare_environment(os.environ)

_ISOLATED_INTEGRATION_LOOP = asyncio.new_event_loop()


def run_isolated(coro):
    """Run Motor integration tests on one process-wide event loop."""
    return _ISOLATED_INTEGRATION_LOOP.run_until_complete(coro)


def pytest_configure(config):
    try:
        check_environment(os.environ)
    except UnsafeEnvironment as error:
        pytest.exit(f"Test fermati, nessun dato toccato: {error}", returncode=4)


def pytest_sessionfinish(session, exitstatus):
    if not _ISOLATED_INTEGRATION_LOOP.is_closed():
        _ISOLATED_INTEGRATION_LOOP.close()
