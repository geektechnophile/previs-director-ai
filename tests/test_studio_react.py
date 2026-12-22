"""React Studio serving tests.

Skipped when no frontend build exists (fresh clone / CI without Node);
the legacy inline page remains the fallback in that case and is covered
by tests/test_studio_panels.py. Build with: cd frontend && npm run build.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from previs.api.app import app
from previs.api.studio_static import studio_dist_dir

pytestmark = pytest.mark.skipif(
    studio_dist_dir() is None,
    reason="no React frontend build found (run: cd frontend && npm run build)",
)


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_studio_serves_react_shell(client):
    res = client.get("/studio")
    assert res.status_code == 200
    assert "text/html" in res.headers.get("content-type", "")
    assert 'id="root"' in res.text
    assert "/studio-assets/" in res.text


def test_studio_assets_are_served(client):
    index = client.get("/studio").text
    assets = re.findall(r'(?:src|href)="(/studio-assets/[^"]+)"', index)
    assert assets, "index.html references no /studio-assets/ files"
    for asset_path in assets:
        resp = client.get(asset_path)
        assert resp.status_code == 200, asset_path
        assert resp.content, asset_path


def test_studio_stages_serves_same_spa(client):
    res = client.get("/studio/stages")
    assert res.status_code == 200
    assert 'id="root"' in res.text


def test_react_build_contains_feature_markers(client):
    index = client.get("/studio").text
    js_path = re.search(r'/studio-assets/assets/[^"]+\.js', index)
    assert js_path, "no JS bundle referenced from index.html"
    js = client.get(js_path.group(0)).text
    # Milestone features ported from the legacy page must be in the bundle:
    # adapter chips, camera line, evidence block, stages inspector, sample.
    for marker in (
        "Adapters:",
        "📷",
        "Evidence",
        "Stage outputs (inspector)",
        "Load sample screenplay",
        "progressBar",
        # Genie one-page flow: animated lamp + one-word options + popups.
        "genie-lamp-hero",
        "Masters",
        "Storyboard",
        "Master Sheet Generation",
        "Storyboard Generation",
        # Enterprise navigation shell: one clean panel at a time behind a
        # sticky destination nav (Inputs / Images / Logs / Metrics / …).
        "section-nav-inner",
        "Run inputs",
        "Adapter status",
        "Agent logs",
        "No storyboard images yet",
        "Review master sheets",
        # Three-axis image-type picker (Finish × Medium × Color) + Arcane.
        "style-picker",
        "Arcane Painted · Color",
        "hand-painted 2D brushstrokes",
        # Smooth gallery pagination.
        "gallery-pager",
        "Per page",
    ):
        assert marker in js, f"React bundle missing legacy feature marker: {marker}"
