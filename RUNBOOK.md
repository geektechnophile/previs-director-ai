# `previs-mvp` Runbook

## 1. Local Setup & Verification

* Copy `.env.example` to `.env` if not already present.
* Run `python3 scripts/check_repo_health.py` to verify module imports and adapter resolution.
* Run `pytest -q` to run the test suite.

## 2. Switching Providers & Adapters via Configuration

All runtime switches are controlled via `.env` or environment variables without code changes:

* **Infrastructure & Storage:** `INFRA_PROVIDER` (`local`, `aws`, `oci`, `azure`), `INFRA_OBJECT_BUCKET`, `INFRA_OBJECT_ENDPOINT`, `OBJECT_VAULT_ADAPTER`.
* **Messaging:** `EVENT_BUS_BACKEND` (`kafka`, `memory`), `EVENT_BUS_TOPIC_PREFIX`, `KAFKA_BOOTSTRAP_SERVERS`.
* **Models:** `TEXT_MODEL_ADAPTER`, `TEXT_MODEL_ID`, `IMAGE_MODEL_ADAPTER`, `IMAGE_MODEL_ID`, `IMAGE_ENDPOINT_URL`, `AUDIO_MODEL_ADAPTER`.
* **Persistence & Flows:** `PERSISTENCE_ADAPTER`, `STATIC_FLOW_ADAPTER`, `AGENT_FLOW_ADAPTER`.

## 3. Studio UI, Live Logs & DLQ

* Open `/studio` on the running API server.
* Use **Studio** to submit screenplays/bracket tags and manage REST webhooks.
* Switch to **Live Logs & I/O** to view live step I/O boxes (with hover-to-expand pop-ups) and inspect or replay dead-letter queue (`DLQ`) events.