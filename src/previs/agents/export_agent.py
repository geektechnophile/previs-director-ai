from __future__ import annotations

import json
import os
import shutil
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from previs.config.settings import settings
from previs.domain.models.asset import UniversalAsset
from previs.services.artifact_store import (
    atomic_write_text,
    resolve_contained_path,
    sha256_file,
    validate_safe_id,
)


def find_ffmpeg() -> str | None:
    configured = os.getenv("PREVIS_FFMPEG") or settings.ffmpeg_path or "ffmpeg"
    found = shutil.which(configured)
    if found:
        return found
    try:
        import imageio_ffmpeg  # type: ignore

        return str(imageio_ffmpeg.get_ffmpeg_exe())
    except Exception:
        return None


def probe_media_file(path: Path, ffmpeg: str | None = None) -> dict[str, Any]:
    """Probe a media file with ffmpeg (-i stderr) when ffprobe is unavailable."""

    exe = ffmpeg or find_ffmpeg()
    if not exe or not Path(path).is_file():
        return {"probed": False, "has_video": False, "duration_s": None}
    import re as _re

    try:
        proc = subprocess.run(
            [exe, "-i", str(path)], capture_output=True, text=True, timeout=60, check=False
        )
    except Exception as exc:
        return {"probed": False, "has_video": False, "duration_s": None, "error": str(exc)}
    err = proc.stderr or ""
    dur_match = _re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", err)
    duration_s = None
    if dur_match:
        duration_s = (
            int(dur_match.group(1)) * 3600 + int(dur_match.group(2)) * 60 + float(dur_match.group(3))
        )
    has_video = "Stream #0" in err and ("Video:" in err)
    return {
        "probed": True,
        "has_video": has_video,
        "duration_s": duration_s,
        "valid_container": has_video and duration_s is not None and duration_s > 0,
    }


def _ffmpeg_filter(fps: int) -> str:
    return (
        f"fps={fps},scale=1280:720:force_original_aspect_ratio=decrease,"
        "pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
    )


def build_animatic_mp4(
    run_id: str,
    frames: list[dict[str, Any]],
    *,
    fps: int | None = None,
    frame_seconds: float | None = None,
    scratch_audio: bool | None = None,
) -> dict[str, Any]:
    # scratch_audio: when enabled the MP4 carries a silent AAC track so
    # players/editors see a well-formed audio stream. It is a silent
    # placeholder track (audio_mode="silent_scratch_track"), NOT dialogue.
    """Build a playable MP4 animatic when FFmpeg is available.

    Returns a structured result instead of raising for missing FFmpeg so the
    manifest can honestly record ``media_ready=false`` with the reason.
    """

    validate_safe_id(run_id, "run_id")
    ffmpeg = find_ffmpeg()
    usable_frames: list[tuple[dict[str, Any], Path]] = []
    for frame in frames:
        raw_path = frame.get("artifact_path") or frame.get("path") or ""
        if raw_path and Path(str(raw_path)).is_file():
            usable_frames.append((frame, Path(str(raw_path))))
    if not usable_frames:
        return {
            "executed": False,
            "media_ready": False,
            "reason": "No rendered frame files exist on disk",
            "frames_used": 0,
        }
    if not ffmpeg:
        return {
            "executed": False,
            "media_ready": False,
            "reason": "FFmpeg is not available; install ffmpeg or the imageio-ffmpeg extra",
            "frames_used": len(usable_frames),
        }

    use_fps = int(fps or settings.animatic_fps or 12)
    seconds = float(frame_seconds or settings.animatic_frame_seconds or 2.0)
    exports_dir = resolve_contained_path(run_id, "exports")
    exports_dir.mkdir(parents=True, exist_ok=True)
    list_path = exports_dir / "_animatic_concat.txt"
    lines: list[str] = []
    for idx, (_frame, path) in enumerate(usable_frames):
        escaped = str(path).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
        if idx < len(usable_frames) - 1:
            lines.append(f"duration {seconds}")
    # Concat demuxer needs the last file repeated to honour its duration in
    # some FFmpeg versions when durations are used.
    lines.append(f"file '{str(usable_frames[-1][1]).replace(chr(39), chr(92) + chr(39) + chr(39))}'")
    list_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    use_scratch_audio = bool(settings.animatic_scratch_audio) if scratch_audio is None else bool(scratch_audio)
    final_path = exports_dir / "animatic.mp4"
    tmp_path = exports_dir / "animatic.tmp.mp4"
    cmd = [
        ffmpeg,
        "-y",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(list_path),
    ]
    if use_scratch_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    cmd += [
        "-vf",
        _ffmpeg_filter(use_fps),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
    ]
    if use_scratch_audio:
        cmd += ["-map", "0:v", "-map", "1:a", "-c:a", "aac", "-shortest"]
    cmd += ["-movflags", "+faststart", str(tmp_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300, check=False)
    except Exception as exc:
        return {
            "executed": True,
            "media_ready": False,
            "reason": f"FFmpeg invocation failed: {exc}",
            "frames_used": len(usable_frames),
            "ffmpeg": ffmpeg,
        }
    if proc.returncode != 0 or not tmp_path.is_file() or tmp_path.stat().st_size == 0:
        return {
            "executed": True,
            "media_ready": False,
            "reason": "FFmpeg failed to encode animatic",
            "stderr": (proc.stderr or "")[-2000:],
            "frames_used": len(usable_frames),
            "ffmpeg": ffmpeg,
        }
    os.replace(tmp_path, final_path)
    probe = probe_media_file(final_path, ffmpeg)
    return {
        "executed": True,
        "media_ready": True,
        "probe": probe,
        "uri": str(final_path),
        "download_uri": f"/runs/{run_id}/agent/exports/animatic.mp4",
        "checksum_sha256": sha256_file(final_path),
        "frames_used": len(usable_frames),
        "fps": use_fps,
        "frame_seconds": seconds,
        "audio_mode": "silent_scratch_track" if use_scratch_audio else "none",
        "ffmpeg": ffmpeg,
        "timestamp": datetime.now(UTC).isoformat(),
    }


class ExportAgent:
    """Exports checksummed manifests and, when available, media bundles."""

    def export_manifest(self, run_id: str, asset: UniversalAsset) -> dict[str, object]:
        validate_safe_id(run_id, "run_id")
        validate_safe_id(asset.identity.asset_id, "asset_id")
        out_path = resolve_contained_path(run_id, "exports", f"{asset.identity.asset_id}_rev{asset.revision}_manifest.json")
        checksum = atomic_write_text(out_path, asset.model_dump_json(indent=2))
        return {
            "exported": True,
            "uri": str(out_path),
            "checksum_sha256": checksum,
            "timestamp": datetime.now(UTC).isoformat(),
        }

    def export_bundle(
        self,
        run_id: str,
        *,
        frames: list[dict[str, Any]] | None = None,
        bible: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Create a ZIP bundle with a checksum manifest."""

        validate_safe_id(run_id, "run_id")
        exports_dir = resolve_contained_path(run_id, "exports")
        exports_dir.mkdir(parents=True, exist_ok=True)
        bundle_path = exports_dir / "bundle.zip"
        manifest_path = exports_dir / "bundle_manifest.json"

        files: list[tuple[Path, str]] = []
        manifest_path_src = resolve_contained_path(run_id, "animatic_manifest.json")
        if manifest_path_src.is_file():
            files.append((manifest_path_src, "animatic_manifest.json"))
        mp4 = exports_dir / "animatic.mp4"
        if mp4.is_file():
            files.append((mp4, "animatic.mp4"))
        bible_path = resolve_contained_path(run_id, "asset_bible.json")
        if bible_path.is_file():
            files.append((bible_path, "asset_bible.json"))
        for frame in frames or []:
            raw = frame.get("artifact_path") or frame.get("path")
            if raw and Path(str(raw)).is_file():
                files.append((Path(str(raw)), f"frames/{Path(str(raw)).name}"))
        if bible:
            for asset in bible.get("assets") or []:
                geometry = asset.get("geometry") or {}
                mesh_uri = geometry.get("mesh_uri")
                if mesh_uri and Path(str(mesh_uri)).is_file():
                    files.append((Path(str(mesh_uri)), f"geometry/{Path(str(mesh_uri)).name}"))
                    for extra in (geometry.get("topology_report") or {}).values():
                        if isinstance(extra, dict):
                            for key in ("obj_uri", "cad_step_uri", "cad_spec_uri"):
                                val = extra.get(key)
                                if val and Path(str(val)).is_file():
                                    files.append((Path(str(val)), f"geometry/{Path(str(val)).name}"))

        # De-duplicate by archive name, keeping the first occurrence.
        seen: set[str] = set()
        unique_files: list[tuple[Path, str]] = []
        for path, arcname in files:
            if arcname not in seen:
                seen.add(arcname)
                unique_files.append((path, arcname))

        manifest = {
            "run_id": run_id,
            "created_at": datetime.now(UTC).isoformat(),
            "files": [
                {
                    "path": arcname,
                    "sha256": sha256_file(path),
                    "bytes": path.stat().st_size,
                }
                for path, arcname in unique_files
            ],
            "media_ready": mp4.is_file(),
        }
        atomic_write_text(manifest_path, json.dumps(manifest, indent=2))

        with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(manifest_path, arcname="bundle_manifest.json")
            for path, arcname in unique_files:
                zf.write(path, arcname=arcname)

        return {
            "exported": True,
            "uri": str(bundle_path),
            "download_uri": f"/runs/{run_id}/agent/exports/bundle.zip",
            "checksum_sha256": sha256_file(bundle_path),
            "manifest_uri": str(manifest_path),
            "files": manifest["files"],
            "media_ready": manifest["media_ready"],
            "timestamp": datetime.now(UTC).isoformat(),
        }
