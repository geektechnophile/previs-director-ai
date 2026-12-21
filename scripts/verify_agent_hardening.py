from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from previs.agents.audit import (
    AgentAuditReport,
    load_agent_run_audit,
    record_agent_run_audit,
)
from previs.agents.redaction import redact_payload
from previs.config.settings import settings
from previs.flow_adapters.sqlite_store import ConflictError, SQLiteStateStore
from previs.messaging.outbox import DurableOutboxBus


def main() -> int:
    # 1. Settings surface check
    for attr in ("event_bus_backend", "infra_provider", "sqlite_db_path", "llm_base_url", "vlm_model"):
        assert hasattr(settings, attr), f"Missing setting: {attr}"

    # 2. SQLite CAS + lease check
    store = SQLiteStateStore()
    key = "verify_hardening_run"
    v1 = store.put_cas(key, {"phase": "init"})
    v2 = store.put_cas(key, {"phase": "active"}, expected_version=v1)
    assert v2 == v1 + 1
    try:
        store.put_cas(key, {"phase": "stale"}, expected_version=v1)
        raise AssertionError("Expected ConflictError on stale CAS write")
    except ConflictError:
        pass
    assert store.acquire_lease(key, "worker-1", ttl_s=15)
    assert not store.acquire_lease(key, "worker-2", ttl_s=15)
    store.release_lease(key, "worker-1")

    # 3. Durable outbox check
    bus = DurableOutboxBus()
    eid = bus.publish("agent.checkpoint", {"token": "secret_123"}, max_attempts=2)
    assert bus.fail(eid, "transient_timeout") == "pending"
    assert bus.fail(eid, "transient_timeout") == "dead_letter"

    # 4. Audit lock + redaction check
    red = redact_payload({"api_key": "abc123", "email": "dev@example.com"})
    assert red["api_key"] == "[REDACTED]"
    assert red["email"] == "[REDACTED_EMAIL]"
    rep = record_agent_run_audit("verify_run", {"status": "ok", "note": "hardening check"})
    assert isinstance(rep, AgentAuditReport)
    loaded = load_agent_run_audit("verify_run")
    assert loaded.run_id == "verify_run"

    # 5. Live API health check (optional if called outside container)
    url = "http://localhost:8000/studio"
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            assert resp.status == 200
        api_status = "200 OK"
    except Exception as exc:
        api_status = f"unreachable ({exc})"

    print(json.dumps({"status": "ok", "api_studio": api_status}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
