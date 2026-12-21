from __future__ import annotations

import hashlib
import random
from datetime import datetime, timezone

from PIL import Image, ImageChops

from previs.domain.models.asset import MaterialAsset, UniversalAsset
from previs.services.artifact_store import resolve_contained_path, validate_safe_id
from previs.services.model_registry import model_registry

_MAP_SIZE = 256
_NOISE_CELLS = 32


def _noise_image(seed: int, size: int = _NOISE_CELLS) -> Image.Image:
    """Deterministic value-noise image (seeded PRNG, bilinear upscale)."""

    rng = random.Random(seed)
    raw = bytes(rng.randrange(256) for _ in range(size * size))
    small = Image.frombytes("L", (size, size), raw)
    return small.resize((_MAP_SIZE, _MAP_SIZE), Image.Resampling.BILINEAR)


def _seed_for(material_id: str, salt: str) -> int:
    digest = hashlib.sha256(f"{material_id}:{salt}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def _parse_hex_color(value: str) -> tuple[int, int, int]:
    text = (value or "#808080").lstrip("#")
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except Exception:
        return (128, 128, 128)


def _generate_maps(material: MaterialAsset, out_dir) -> dict[str, str]:
    """Generate procedural PBR map artefacts; returns paths by map role.

    Maps are synthesised deterministically from the material's declared
    parameters (base colour, roughness) — they are procedural textures,
    not scanned/photographed surfaces, and are labelled as such in the
    material record.
    """

    out_dir.mkdir(parents=True, exist_ok=True)
    base_rgb = _parse_hex_color(material.base_color)

    # Base colour: declared colour modulated by value noise (0.82..1.08).
    noise = _noise_image(_seed_for(material.material_id, "base"))
    factor = noise.point(lambda v: int(210 + (v / 255.0) * 65))  # ~0.82..1.08 of 255 scale
    solid = Image.new("RGB", (_MAP_SIZE, _MAP_SIZE), base_rgb)
    tinted = ImageChops.multiply(solid, Image.merge("RGB", (factor, factor, factor)))
    base_path = out_dir / f"{material.material_id}_base_color.png"
    tinted.save(base_path)

    # Roughness: grayscale centred on declared roughness (±0.08 noise).
    centre = int(max(0.0, min(1.0, material.roughness)) * 255)
    rough_noise = _noise_image(_seed_for(material.material_id, "roughness"))
    rough = rough_noise.point(lambda v: max(0, min(255, centre + int((v - 128) * 0.16))))
    rough_path = out_dir / f"{material.material_id}_roughness.png"
    rough.save(rough_path)

    # Normal: tangent-space flat normal perturbed by noise gradients.
    nr = _noise_image(_seed_for(material.material_id, "normal_x")).point(lambda v: int(112 + (v / 255.0) * 32))
    ng = _noise_image(_seed_for(material.material_id, "normal_y")).point(lambda v: int(112 + (v / 255.0) * 32))
    nb = Image.new("L", (_MAP_SIZE, _MAP_SIZE), 255)
    normal_path = out_dir / f"{material.material_id}_normal.png"
    Image.merge("RGB", (nr, ng, nb)).save(normal_path)

    return {
        "base_color": str(base_path),
        "roughness": str(rough_path),
        "normal": str(normal_path),
    }


class MaterialAgent:
    """PBR material definitions with procedural texture-map generation.

    When a run_id is available, deterministic procedural maps (base
    colour / roughness / normal) are generated per material and stored
    as artefacts under the run. Without a run_id no files are written
    and the result says so (maps need a contained artefact home).
    """

    def run(self, asset: UniversalAsset, run_id: str | None = None) -> dict[str, object]:
        if not asset.materials:
            asset.materials.append(
                MaterialAsset(
                    material_id=f"mat_{asset.identity.asset_id}_default",
                    physical_material="unspecified_matte",
                    base_color="#808080",
                    roughness=0.65,
                    metallic=0.0,
                )
            )
        cap = model_registry.get("pbr_procedural_maps")
        maps_written = 0
        if run_id:
            validate_safe_id(run_id, "run_id")
            validate_safe_id(asset.identity.asset_id, "asset_id")
            out_dir = resolve_contained_path(run_id, "materials", asset.identity.asset_id)
            for material in asset.materials:
                if not material.maps:
                    material.maps = _generate_maps(material, out_dir)
                    material.measured_or_reference_properties["maps_generated"] = "procedural_v1"
                maps_written += len(material.maps)
        return {
            "stage": "materials_pbr",
            "executed": (maps_written > 0) if run_id else bool(cap and cap.available),
            "materials_count": len(asset.materials),
            "maps_present": sum(len(m.maps) for m in asset.materials),
            "maps_generated_this_run": maps_written,
            "map_mode": "procedural_v1" if maps_written else None,
            "reason": None if run_id else "run_id required to persist procedural map artefacts",
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
