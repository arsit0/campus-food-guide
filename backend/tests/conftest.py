from time import monotonic, sleep

import httpx
import pytest
from sqlalchemy import text


@pytest.fixture(autouse=True)
def prohibit_real_http(monkeypatch):
    """All automated tests must explicitly inject a transport; never call real WeChat."""
    def blocked(*args, **kwargs):
        raise AssertionError('Real HTTP is disabled in automated tests')
    monkeypatch.setattr(httpx.HTTPTransport, 'handle_request', blocked)


@pytest.fixture
def wait_for_identity_lock():
    """Observe an actual InnoDB waiter, not just a worker starting a request."""
    def wait(engine, blocker, worker):
        statement = text("""
            SELECT l.OBJECT_NAME
            FROM performance_schema.data_lock_waits w
            JOIN performance_schema.threads t ON t.THREAD_ID=w.BLOCKING_THREAD_ID
            JOIN performance_schema.data_locks l ON l.ENGINE_LOCK_ID=w.REQUESTING_ENGINE_LOCK_ID
            WHERE t.PROCESSLIST_ID=:blocker AND l.OBJECT_SCHEMA=DATABASE()
              AND l.OBJECT_NAME IN ('app_user', 'admin_credential')
              AND l.LOCK_TYPE='RECORD' AND l.LOCK_STATUS='WAITING'
        """)
        deadline = monotonic() + 8
        with engine.connect() as conn:
            while monotonic() < deadline:
                if worker.done():
                    worker.result()
                    pytest.fail('Operation completed before the identity lock was released')
                if conn.scalar(statement, {'blocker': blocker}):
                    return
                sleep(0.02)
        pytest.fail('No database identity lock wait observed')
    return wait
