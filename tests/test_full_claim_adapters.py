"""Full-claim adapter tests (roadmap 9e/9f/9g): evidence search provider,
scratch-audio animatic, Kafka outbox relay."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from previs.agents.evidence_search import (
    DuckDuckGoEvidenceSearch,
    EvidenceSearchUnavailable,
    get_evidence_search_provider,
    parse_duckduckgo_html,
)
from previs.messaging.kafka_publisher import (
    KafkaPublisher,
    KafkaUnavailableError,
    relay_outbox,
)
from previs.messaging.outbox import DurableOutboxBus

DDG_HTML = """
<html><body>
<div class="result">
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fspec.pdf">Satchel spec sheet</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fspec.pdf">Width 32 cm, height <b>24 cm</b></a>
</div>
<div class="result">
<a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fguide">Courier gear guide</a>
<a class="result__snippet" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org%2Fguide">Choosing a courier satchel</a>
</div>
</body></html>
"""


def test_duckduckgo_parse_and_search_with_fake_fetcher():
    results = parse_duckduckgo_html(DDG_HTML, max_results=5)
    assert len(results) == 2
    assert results[0]["url"] == "https://example.com/spec.pdf"
    assert results[0]["title"] == "Satchel spec sheet"
    assert "24 cm" in results[0]["snippet"]

    provider = DuckDuckGoEvidenceSearch(fetcher=lambda url: DDG_HTML)
    found = provider.search("courier satchel dimensions", max_results=1)
    assert len(found) == 1 and found[0]["url"] == "https://example.com/spec.pdf"


def test_search_unavailable_when_not_configured(monkeypatch):
    from previs.config.settings import settings

    monkeypatch.setattr(settings, "evidence_search_provider", "none")
    with pytest.raises(EvidenceSearchUnavailable, match="not configured|EVIDENCE_SEARCH_PROVIDER"):
        get_evidence_search_provider()


@pytest.fixture()
def client():
    with TestClient(app_client()) as test_client:
        yield test_client


def app_client():
    from previs.api.app import app

    return app


def test_evidence_search_endpoint_503_without_provider(client, monkeypatch):
    monkeypatch.delenv("PREVIS_IMAGE_BACKEND", raising=False)
    from previs.config.settings import settings

    monkeypatch.setattr(settings, "evidence_search_provider", "none")
    res = client.post(
        "/runs/search_run/assets/extract-and-generate",
        json={
            "project_id": "proj_test",
            "screenplay_text": "EXT. STATION - NIGHT\nMara adjusts her satchel.\n",
            "image_backend": "placeholder",
            "generate_sheets": False,
        },
    )
    assert res.status_code == 200, res.text
    asset_id = res.json()["assets"][0]["identity"]["asset_id"]
    search = client.post(
        f"/runs/search_run/assets/{asset_id}/evidence/search",
        json={"query": "courier satchel dimensions"},
    )
    assert search.status_code == 503
    assert "provider" in search.json()["detail"]


class _FakeProducer:
    def __init__(self):
        self.sent: list[tuple[str, dict]] = []

    def send(self, topic, payload):
        self.sent.append((topic, payload))

    def flush(self):
        pass


def test_kafka_relay_drains_outbox(tmp_path: Path):
    bus = DurableOutboxBus(db_path=tmp_path / "outbox.db")
    bus.publish("previs.events", {"run_id": "r1", "event": "a"})
    bus.publish("previs.events", {"run_id": "r1", "event": "b"})
    producer = _FakeProducer()
    publisher = KafkaPublisher(producer=producer)
    summary = relay_outbox(publisher, bus)
    assert summary == {"relayed": 2, "failed": 0, "pending_seen": 2}
    assert [p["event"] for _t, p in producer.sent] == ["a", "b"]
    assert bus.fetch_pending() == []


def test_kafka_unconfigured_raises(monkeypatch):
    monkeypatch.setattr("previs.messaging.kafka_publisher.settings.kafka_bootstrap_servers", "", raising=False)
    publisher = KafkaPublisher(bootstrap_servers="")
    assert publisher.configured is False
    with pytest.raises(KafkaUnavailableError):
        publisher.publish("previs.events", {"x": 1})


def test_scratch_audio_animatic(tmp_path: Path):
    from previs.agents.export_agent import build_animatic_mp4, find_ffmpeg

    if not find_ffmpeg():
        pytest.skip("ffmpeg not available in this environment")
    frame_path = tmp_path / "frame.png"
    Image.new("RGB", (320, 180), (30, 60, 90)).save(frame_path)
    frames = [{"artifact_path": str(frame_path), "frame_id": "FRM_001"}]
    silent = build_animatic_mp4("audio_run", frames)
    assert silent["media_ready"] is True
    assert silent["audio_mode"] == "none"
    with_audio = build_animatic_mp4("audio_run", frames, scratch_audio=True)
    assert with_audio["media_ready"] is True
    assert with_audio["audio_mode"] == "silent_scratch_track"
    assert Path(with_audio["uri"]).is_file()
