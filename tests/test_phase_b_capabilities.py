"""Phase B capability upgrades (Prototype Value roadmap):

- asset_extraction: implemented when OLLAMA_URL is configured (bundled
  Ollama sidecar in docker-compose); heuristic-only otherwise.
- visual_critic: implemented when the VLM critic is enabled (bundled
  Ollama VLM); graceful Pillow fallback when the VLM is unreachable.
- evidence_resolution: implemented with the bundled self-hosted
  SearXNG provider; candidates-only search semantics unchanged.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from PIL import Image

from previs.agents import evidence_search
from previs.agents.asset_extractor import UniversalAssetExtractor
from previs.agents.evidence_search import (
    EvidenceSearchUnavailable,
    get_evidence_search_provider,
    parse_searxng_json,
)
from previs.agents.workers import evaluate_frame_with_vlm
from previs.config.settings import settings
from previs.services.capabilities import build_capability_report


def _status(cap_id: str) -> str:
    report = build_capability_report()
    return {c["id"]: c["status"] for c in report["capabilities"]}[cap_id]


# --- SearXNG provider -------------------------------------------------------

def test_parse_searxng_json():
    payload = json.dumps(
        {
            "results": [
                {"title": "Oak <b>density</b>", "url": "https://example.test/oak", "content": "720 kg/m3"},
                {"title": "Steel", "url": "https://example.test/steel", "content": "7850 kg/m3"},
            ]
        }
    )
    results = parse_searxng_json(payload, max_results=5)
    assert [r["url"] for r in results] == ["https://example.test/oak", "https://example.test/steel"]
    assert results[0]["snippet"] == "720 kg/m3"
    assert parse_searxng_json("not json") == []


def test_searxng_provider_search(monkeypatch):
    monkeypatch.setattr(settings, "evidence_search_provider", "searxng")
    monkeypatch.setattr(settings, "evidence_searxng_url", "http://searxng:8080")
    seen: dict[str, str] = {}

    def fake_fetcher(url: str) -> str:
        seen["url"] = url
        return json.dumps({"results": [{"title": "T", "url": "https://x.test", "content": "S"}]})

    provider = get_evidence_search_provider(fetcher=fake_fetcher)
    assert provider.name == "searxng"
    out = provider.search("oak density")
    assert out == [{"title": "T", "url": "https://x.test", "snippet": "S"}]
    assert "format=json" in seen["url"]
    assert "oak+density" in seen["url"]


def test_search_unavailable_without_provider(monkeypatch):
    monkeypatch.setattr(settings, "evidence_search_provider", "none")
    with pytest.raises(EvidenceSearchUnavailable):
        get_evidence_search_provider()


# --- capability statuses flip with bundled-profile configuration -------------

def test_extraction_status_follows_ollama_url(monkeypatch):
    monkeypatch.delenv("OLLAMA_URL", raising=False)
    assert _status("asset_extraction") == "partial"
    monkeypatch.setenv("OLLAMA_URL", "http://ollama:11434")
    assert _status("asset_extraction") == "implemented"


def test_critic_status_follows_vlm_flag(monkeypatch):
    monkeypatch.setattr(settings, "vlm_enabled", False)
    assert _status("visual_critic") == "partial"
    monkeypatch.setattr(settings, "vlm_enabled", True)
    assert _status("visual_critic") == "implemented"


def test_evidence_status_follows_searxng_bundling(monkeypatch):
    monkeypatch.delenv("EVIDENCE_SEARXNG_URL", raising=False)
    monkeypatch.setattr(settings, "evidence_search_provider", "none")
    monkeypatch.setattr(settings, "evidence_searxng_url", "")
    assert _status("evidence_resolution") == "partial"
    monkeypatch.setattr(settings, "evidence_search_provider", "searxng")
    monkeypatch.setattr(settings, "evidence_searxng_url", "http://searxng:8080")
    assert _status("evidence_resolution") == "implemented"


# --- VLM critic graceful fallback --------------------------------------------

def test_vlm_enabled_but_unreachable_falls_back_to_pillow(tmp_path: Path, monkeypatch):
    img = tmp_path / "frame.png"
    Image.new("RGB", (64, 48), (240, 240, 235)).save(img)
    monkeypatch.setattr(settings, "vlm_enabled", True)
    monkeypatch.setattr(settings, "llm_base_url", "http://127.0.0.1:1")
    monkeypatch.setattr(settings, "require_real_llm", False)
    result = evaluate_frame_with_vlm(img, "a frame")
    # Pillow verdict preserved; VLM failure recorded, not fatal.
    assert result["critic_source"] == "pillow"
    assert result["method"] == "pillow_edge_luma_fallback"
    assert "vlm_error" in result


# --- LLM extraction against a fake Ollama -------------------------------------

def test_llm_extraction_merges_fake_ollama_response(monkeypatch):
    payload_items = [
        {
            "name": "ORB",
            "domain": "fictional_conceptual",
            "category": "prop_or_object",
            "real_world_or_fictional": "fictional",
            "scene_id": "SC_001",
            "context_note": "glowing orb",
        }
    ]

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = json.dumps({"response": json.dumps(payload_items)}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{server.server_address[1]}")
        extractor = UniversalAssetExtractor()
        items = extractor._try_llm_extract("MARA holds the ORB.")
        assert items is not None and items[0]["name"] == "ORB"
        assets = extractor.extract("INT. VAULT - NIGHT\nMARA holds the glowing ORB over the console.\n")
        assert any("ORB" in a.identity.canonical_name.upper() for a in assets)
    finally:
        server.shutdown()
        server.server_close()


def test_evidence_search_module_reexports():
    # Smoke: provider factory surface used by routes stays importable.
    assert hasattr(evidence_search, "SearxngEvidenceSearch")
