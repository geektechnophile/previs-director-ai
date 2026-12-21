from __future__ import annotations

import json
import logging
import os
import urllib.request
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def upload_image_to_comfyui(image_path: str | Path, base_url: str | None = None) -> str | None:
    """Uploads a local PNG to ComfyUI /upload/image and returns the remote filename."""
    p = Path(image_path)
    if not p.exists() or not p.is_file():
        return None
    url = (base_url or os.getenv("COMFYUI_URL", "http://host.docker.internal:8188")).rstrip(
        "/"
    ) + "/upload/image"
    boundary = "----PrevisIPAdapterBoundary"
    filename = p.name
    file_bytes = p.read_bytes()

    body = (
        (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="image"; filename="{filename}"\r\n'
            f"Content-Type: image/png\r\n\r\n"
        ).encode()
        + file_bytes
        + (
            f"\r\n--{boundary}\r\n"
            f'Content-Disposition: form-data; name="overwrite"\r\n\r\ntrue'
            f"\r\n--{boundary}--\r\n"
        ).encode()
    )

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            return str(data.get("name") or filename)
    except Exception:
        logger.debug("ComfyUI image upload failed for %s", p, exc_info=True)
        return None


def inject_ipadapter_into_workflow(
    workflow: dict[str, Any],
    remote_image_name: str,
    model_node_id: str = "4",
    sampler_node_id: str = "3",
    weight: float = 0.72,
    preset: str = "PLUS (high strength)",
) -> dict[str, Any]:
    """Attaches LoadImage + IPAdapterUnifiedLoader + IPAdapterAdvanced to an SDXL workflow graph."""
    if not remote_image_name:
        return workflow

    workflow["90"] = {
        "class_type": "LoadImage",
        "inputs": {"image": remote_image_name, "upload": "image"},
    }
    workflow["91"] = {
        "class_type": "IPAdapterUnifiedLoader",
        "inputs": {"model": [model_node_id, 0], "preset": preset},
    }
    workflow["92"] = {
        "class_type": "IPAdapterAdvanced",
        "inputs": {
            "model": ["91", 0],
            "ipadapter": ["91", 1],
            "image": ["90", 0],
            "weight": weight,
            "weight_type": "linear",
            "combine_embeds": "concat",
            "start_at": 0.0,
            "end_at": 0.85,
            "embeds_scaling": "V only",
        },
    }
    if sampler_node_id in workflow and "inputs" in workflow[sampler_node_id]:
        workflow[sampler_node_id]["inputs"]["model"] = ["92", 0]
    return workflow


def find_approved_asset_reference_png(run_id: str) -> str | None:
    """Returns the first approved non-placeholder master sheet PNG path from AssetBible, if present."""
    try:
        from previs.agents.asset_bible import load_bible

        bible = load_bible(run_id)
        if not bible:
            return None
        for asset in bible.assets:
            if asset.status != "approved":
                continue
            for art in reversed(asset.artefacts):
                if art.kind == "image" and not art.is_placeholder and art.uri:
                    p = Path(art.uri)
                    if p.exists():
                        return str(p)
    except Exception:
        logger.debug("Failed to resolve approved reference PNG for run %s", run_id, exc_info=True)
        return None
    return None
