"""Image-to-3D reconstruction adapters (HTTP service + local TripoSR).

Two execution paths, in priority order:

1. **Local TripoSR** (:class:`LocalTripoSRAdapter`) — in-process
   reconstruction when the TripoSR runtime is installed
   (``pip install ".[image3d]"`` plus the TripoSR package itself).
2. **HTTP service** — when an operator configures
   ``PREVIS_IMAGE3D_URL`` (or ``settings.image3d_url``), geometry
   generation delegates to that service under this explicit contract:

- ``GET  {base}/health``                  -> 200 when ready
- ``POST {base}/image-to-3d``             -> ``{"job_id": "..."}``
  (multipart form: ``image`` file part + ``params`` JSON part with
  ``scale_m`` = target maximum extent in metres)
- ``GET  {base}/jobs/{job_id}``           -> ``{"status": "completed", "glb_url": "/files/<name>.glb"}``
  (or ``{"status": "failed", "error": "..."}``)
- ``GET  {glb_url}`` (resolved on base)   -> GLB bytes

Anything else (no URL configured, unreachable, job failed, timeout)
raises :class:`ImageTo3DUnavailableError`; callers fall back to the
labelled proxy-box path and record the reason.
"""

from __future__ import annotations

import json
import mimetypes
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any


class ImageTo3DUnavailableError(RuntimeError):
    pass


def resolve_image3d_base_url(explicit: str | None = None) -> str:
    if explicit:
        return explicit.rstrip("/")
    env_url = os.getenv("PREVIS_IMAGE3D_URL") or ""
    if env_url:
        return env_url.rstrip("/")
    try:
        from previs.config.settings import settings

        return (settings.image3d_url or "").rstrip("/")
    except Exception:
        return ""


class ImageTo3DHttpAdapter:
    adapter_name = "image3d_http"

    def __init__(self, base_url: str | None = None, timeout_s: float | None = None) -> None:
        self.base_url = resolve_image3d_base_url(base_url)
        if timeout_s is None:
            try:
                from previs.config.settings import settings

                timeout_s = float(settings.image3d_timeout_s or 120.0)
            except Exception:
                timeout_s = 120.0
        self.timeout_s = timeout_s

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def health_check(self) -> bool:
        if not self.base_url:
            return False
        try:
            with urllib.request.urlopen(f"{self.base_url}/health", timeout=3) as resp:  # noqa: S310 - operator-configured service
                return resp.status == 200
        except Exception:
            return False

    def _multipart_body(self, image_path: Path, params: dict[str, Any]) -> tuple[bytes, str]:
        boundary = f"previs-{uuid.uuid4().hex}"
        chunks: list[bytes] = []
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="params"\r\n'
                f"Content-Type: application/json\r\n\r\n"
                f"{json.dumps(params)}\r\n"
            ).encode()
        )
        mime = mimetypes.guess_type(str(image_path))[0] or "application/octet-stream"
        chunks.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="image"; filename="{image_path.name}"\r\n'
                f"Content-Type: {mime}\r\n\r\n"
            ).encode()
        )
        chunks.append(image_path.read_bytes())
        chunks.append(f"\r\n--{boundary}--\r\n".encode())
        return b"".join(chunks), f"multipart/form-data; boundary={boundary}"

    def _request_json(self, req: urllib.request.Request, timeout: float) -> dict[str, Any]:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - operator-configured service
            data = json.loads(resp.read().decode("utf-8", "ignore") or "{}")
        return data if isinstance(data, dict) else {}

    def generate_glb_bytes(self, image_path: Path, scale_m: float) -> bytes:
        """Submit one reconstruction job and return GLB bytes."""

        if not self.base_url:
            raise ImageTo3DUnavailableError("image-to-3D service not configured (set PREVIS_IMAGE3D_URL)")
        if not Path(image_path).is_file():
            raise ImageTo3DUnavailableError(f"source image not found: {image_path}")
        body, content_type = self._multipart_body(Path(image_path), {"scale_m": float(scale_m)})
        req = urllib.request.Request(
            f"{self.base_url}/image-to-3d",
            data=body,
            headers={"Content-Type": content_type},
            method="POST",
        )
        try:
            accepted = self._request_json(req, timeout=30)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise ImageTo3DUnavailableError(f"image-to-3D submission failed at {self.base_url}: {exc}") from exc
        job_id = str(accepted.get("job_id") or "")
        if not job_id:
            raise ImageTo3DUnavailableError(f"image-to-3D service did not return job_id: {accepted!r}")

        deadline = time.monotonic() + self.timeout_s
        while time.monotonic() < deadline:
            time.sleep(0.5)
            try:
                status_payload = self._request_json(
                    urllib.request.Request(f"{self.base_url}/jobs/{urllib.parse.quote(job_id)}", method="GET"),
                    timeout=15,
                )
            except (urllib.error.URLError, TimeoutError, OSError):
                continue
            status = str(status_payload.get("status") or "").lower()
            if status == "failed":
                raise ImageTo3DUnavailableError(f"image-to-3D job {job_id} failed: {status_payload.get('error') or 'unknown error'}")
            if status == "completed":
                glb_url = str(status_payload.get("glb_url") or "")
                if not glb_url:
                    raise ImageTo3DUnavailableError(f"image-to-3D job {job_id} completed without glb_url")
                absolute = urllib.parse.urljoin(f"{self.base_url}/", glb_url)
                try:
                    with urllib.request.urlopen(absolute, timeout=30) as resp:  # noqa: S310
                        return resp.read()
                except (urllib.error.URLError, TimeoutError, OSError) as exc:
                    raise ImageTo3DUnavailableError(f"GLB download failed: {exc}") from exc
        raise ImageTo3DUnavailableError(f"image-to-3D job {job_id} timed out after {self.timeout_s:.0f}s")


def _triposr_available() -> bool:
    """True when the TripoSR runtime imports cleanly (never raises)."""

    try:
        import torch  # noqa: F401
        import triposr  # noqa: F401

        return True
    except Exception:
        return False


class LocalTripoSRAdapter:
    """In-process image-to-3D via TripoSR (Stability AI single-image LRM).

    Bundled with the ``image3d`` extra; model weights download lazily on
    first use. The renderer is injectable so tests can exercise the glue
    without torch. Reconstruction is single-view and therefore
    approximate — the mesh is scaled to the asset's target extents by the
    caller, exactly like the HTTP path.
    """

    adapter_name = "image3d_local_triposr"

    def __init__(self, renderer=None, device: str | None = None) -> None:
        self._renderer = renderer
        self._device = device
        self._model = None

    @property
    def configured(self) -> bool:
        return self._renderer is not None or _triposr_available()

    def _load_model(self):
        if self._model is None:
            import torch
            from triposr.model import TripoSR  # type: ignore

            device = self._device or ("cuda" if torch.cuda.is_available() else "cpu")
            model = TripoSR.from_pretrained("stabilityai/TripoSR", trust_remote_code=True)
            self._model = model.to(device).eval()
            self._device = device
        return self._model

    def _default_renderer(self, image_path: Path, scale_m: float) -> bytes:
        import io as _io

        import torch
        from PIL import Image
        from triposr.utils import remove_background, resize_foreground

        model = self._load_model()
        image = Image.open(image_path).convert("RGB")
        image = remove_background(image)
        image = resize_foreground(image, 0.85)
        with torch.no_grad():
            scene_codes = model.encode_multiview(image)
            meshes = model.extract_mesh(scene_codes)
        # First mesh if multiple; export GLB bytes.
        mesh = meshes[0] if isinstance(meshes, (list, tuple)) else meshes
        buf = _io.BytesIO()
        mesh.export(buf, file_type="glb")
        return buf.getvalue()

    def generate_glb_bytes(self, image_path: Path, scale_m: float) -> bytes:
        if not self.configured:
            raise ImageTo3DUnavailableError(
                "TripoSR runtime not installed (pip install '.[image3d]' + TripoSR package)"
            )
        renderer = self._renderer or self._default_renderer
        return renderer(Path(image_path), float(scale_m))
