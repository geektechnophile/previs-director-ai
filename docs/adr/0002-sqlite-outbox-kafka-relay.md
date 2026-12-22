# ADR-0002 — SQLite canonical store with transactional outbox; Kafka as relay

- **Status:** Accepted (2026-12-21)
- **Context:** Runs must survive crashes/restarts, and event consumers (optional) want a
  Kafka feed — but a broker outage must never lose run history.
- **Decision:** SQLite is the canonical store for runs, jobs and a transactional outbox.
  Domain events are written to the outbox in the same transaction as the state change.
  When `KAFKA_BOOTSTRAP_SERVERS` is set, a relay drains the outbox to Kafka at-least-once
  (Redpanda locally). Consumers deduplicate on event id.
- **Alternatives considered:** Kafka-first event sourcing (broker becomes a hard dependency
  for basic operation; heavier local dev story); dual-write without outbox (partial-failure
  divergence).
- **Consequences:** (+) Zero-dependency local operation; broker loss = backlog, not data
  loss. (−) Single-writer SQLite caps multi-replica scaling — migration path documented
  (Postgres adapter exists behind the same interface; see DEPLOYMENT §4.3).
