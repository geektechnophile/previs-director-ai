from __future__ import annotations

import re
from typing import Literal

# Image "type" is selected on three independent axes, then resolved to one
# canonical preset key:
#   color:  bw (black & white line/values) | mono (monochrome grayscale) | color
#   medium: 2d | 3d | blend (painted 2D-over-3D, used by the Arcane finish)
#   finish: sketch (hand-drawn) | photo (photorealistic) | arcane (painterly)
# The Studio renders this as three segmented controls; API callers may pass
# any canonical key or alias below as ``image_style``.

StyleColor = Literal["bw", "mono", "color"]
StyleMedium = Literal["2d", "3d", "blend"]
StyleFinish = Literal["sketch", "photo", "arcane"]

IMAGE_STYLE_PRESETS: dict[str, dict[str, str]] = {
    "sketch_line_drawing": {
        "label": "2D Sketch · B&W Line",
        "positive": (
            "black-and-white outline sketch, clean pencil and ink technical line drawing, "
            "architectural wireframe clarity, orthographic drafting style, pure white background, "
            "high contrast monochrome line art, zero color"
        ),
        "negative": (
            "color, RGB, painted, photorealistic, glossy, 3d shading, gradients, "
            "blurry, muddy, watermark, text, logo"
        ),
    },
    "pencil_monochrome": {
        "label": "2D Sketch · Monochrome",
        "positive": (
            "monochrome pencil drawing with soft tonal shading, graphite strokes and "
            "grayscale values, hand-drawn 2D sketch shading on paper, no color"
        ),
        "negative": (
            "color, saturated, RGB, photorealistic, 3d render, glossy, "
            "blurry, muddy, watermark, text, logo"
        ),
    },
    "sketch_color": {
        "label": "2D Sketch · Color",
        "positive": (
            "colored pencil sketch, vibrant hand-drawn color washes over visible pencil "
            "linework, storybook preliminary concept sketch, paper texture"
        ),
        "negative": (
            "black and white, monochrome, photorealistic, 3d render, glossy, "
            "blurry, muddy, watermark, text, logo"
        ),
    },
    "photoreal_grayscale": {
        "label": "2D Photo · B&W",
        "positive": (
            "photorealistic grayscale rendering, realistic lighting, soft shadows, physical depth, "
            "detailed surface textures and real-world materials, completely desaturated without colors, "
            "studio clarity, film-grade tonal range"
        ),
        "negative": (
            "color, RGB, saturated, cartoon, anime, flat illustration, line art, "
            "blurry, low detail, watermark, text, logo"
        ),
    },
    "photoreal_monochrome": {
        "label": "2D Photo · Monochrome",
        "positive": (
            "photorealistic black-and-white monochrome photograph, crisp photographic details, "
            "dramatic contrast, realistic reflections and deep shadows, fine 35mm film grain, "
            "high-end editorial lighting, zero color"
        ),
        "negative": (
            "color, RGB, sepia, tinted, cartoon, sketch, wireframe, flat lighting, "
            "blurry, noisy, watermark, text, logo"
        ),
    },
    "photoreal_color": {
        "label": "2D Photo · Color",
        "positive": (
            "photorealistic color cinematography, natural vivid colors, realistic lighting and "
            "materials, fine photographic detail, shallow depth of field, cinematic film still"
        ),
        "negative": (
            "black and white, monochrome, grayscale, sepia, sketch, line art, cartoon, anime, "
            "flat illustration, blurry, low detail, watermark, text, logo"
        ),
    },
    "wireframe_3d": {
        "label": "3D Technical · B&W",
        "positive": (
            "black-and-white technical 3D wireframe render, thin white construction lines on a "
            "dark background, CAD viewport line shading, orthographic engineering drawing"
        ),
        "negative": (
            "color, RGB, photorealistic, solid shaded surfaces, hand-drawn sketch, "
            "blurry, muddy, watermark, text, logo"
        ),
    },
    "clay_3d": {
        "label": "3D Clay · Monochrome",
        "positive": (
            "3D clay render in a single neutral matte grey material, emphasizing shape, geometry, "
            "surface structure, ambient occlusion and soft studio shadows, clean neutral cyclorama background, "
            "production modeling turntable aesthetic, zero color"
        ),
        "negative": (
            "color, RGB, painted texture, glossy plastic, photorealistic skin, neon, "
            "lens flare, cluttered background, blurry, watermark, text, logo"
        ),
    },
    "recon_3d_photoreal": {
        "label": "3D Photo · Color",
        "positive": (
            "3D photorealistic reconstruction from technical sketch, three-dimensional solid geometry, "
            "accurate depth and perspective, physically based realistic materials and textures, "
            "global illumination, studio lighting, crisp edges"
        ),
        "negative": (
            "2d flat sketch, line drawing, wireframe only, unfinished mesh, cartoon, "
            "blurry, distorted geometry, watermark, text, logo"
        ),
    },
    "arcane_painted": {
        "label": "Arcane Painted · Color",
        "positive": (
            "Arcane-style painterly concept art: characters and environments built as stylized "
            "3D models finished with expressive hand-painted 2D brushstrokes, visible paint "
            "texture and stylized forms, dramatic painterly lighting, rich saturated color "
            "grading, animated series concept-art frame, every frame looks like moving concept art"
        ),
        "negative": (
            "photorealistic photograph, flat vector cartoon, plain unpainted 3D render, "
            "clean CGI, glossy plastic, blurry, muddy, watermark, text, logo"
        ),
    },
    "arcane_painted_mono": {
        "label": "Arcane Painted · Monochrome",
        "positive": (
            "Arcane-style painterly concept art in monochrome: characters and environments built "
            "as stylized 3D models finished with expressive hand-painted 2D brushstrokes, visible "
            "paint texture and stylized forms, dramatic painterly lighting, fully desaturated "
            "grayscale values, animated series concept-art frame, every frame looks like moving concept art"
        ),
        "negative": (
            "color, RGB, saturated, photorealistic photograph, flat vector cartoon, "
            "plain unpainted 3D render, glossy plastic, blurry, muddy, watermark, text, logo"
        ),
    },
}

DEFAULT_IMAGE_STYLE = "sketch_line_drawing"

# Canonical axes per preset key (single source for the Studio picker).
STYLE_AXES: dict[str, dict[str, str]] = {
    "sketch_line_drawing": {"color": "bw", "medium": "2d", "finish": "sketch"},
    "pencil_monochrome": {"color": "mono", "medium": "2d", "finish": "sketch"},
    "sketch_color": {"color": "color", "medium": "2d", "finish": "sketch"},
    "photoreal_grayscale": {"color": "bw", "medium": "2d", "finish": "photo"},
    "photoreal_monochrome": {"color": "mono", "medium": "2d", "finish": "photo"},
    "photoreal_color": {"color": "color", "medium": "2d", "finish": "photo"},
    "wireframe_3d": {"color": "bw", "medium": "3d", "finish": "sketch"},
    "clay_3d": {"color": "mono", "medium": "3d", "finish": "photo"},
    "recon_3d_photoreal": {"color": "color", "medium": "3d", "finish": "photo"},
    "arcane_painted": {"color": "color", "medium": "blend", "finish": "arcane"},
    "arcane_painted_mono": {"color": "mono", "medium": "blend", "finish": "arcane"},
}

# Safe aliases if any older script still sends legacy keys
LEGACY_ALIASES: dict[str, str] = {
    "storyboard": "sketch_line_drawing",
    "lineart": "sketch_line_drawing",
    "color_key": "photoreal_monochrome",
    "sketch_2d_bw": "sketch_line_drawing",
    "sketch_3d_bw": "wireframe_3d",
    "arcane": "arcane_painted",
    "arcane_color": "arcane_painted",
    "arcane_monochrome": "arcane_painted_mono",
    "painterly": "arcane_painted",
    "photo_color": "photoreal_color",
    "color_photo": "photoreal_color",
    "photorealistic_color": "photoreal_color",
    "pencil_mono": "pencil_monochrome",
    "pencil_shaded_mono": "pencil_monochrome",
    "color_sketch": "sketch_color",
    "colored_sketch": "sketch_color",
    "coloured_sketch": "sketch_color",
    "wireframe": "wireframe_3d",
}

# Every (finish, medium, color) combination resolves to the nearest real
# preset; combinations without a dedicated preset map to their closest
# neighbour rather than silently defaulting to sketch.
_AXIS_STYLE_TABLE: dict[tuple[str, str, str], str] = {
    ("arcane", "blend", "color"): "arcane_painted",
    ("arcane", "blend", "mono"): "arcane_painted_mono",
    ("arcane", "blend", "bw"): "arcane_painted_mono",
    ("sketch", "2d", "bw"): "sketch_line_drawing",
    ("sketch", "2d", "mono"): "pencil_monochrome",
    ("sketch", "2d", "color"): "sketch_color",
    ("sketch", "3d", "bw"): "wireframe_3d",
    ("sketch", "3d", "mono"): "clay_3d",
    ("sketch", "3d", "color"): "sketch_color",
    ("photo", "2d", "bw"): "photoreal_grayscale",
    ("photo", "2d", "mono"): "photoreal_monochrome",
    ("photo", "2d", "color"): "photoreal_color",
    ("photo", "3d", "bw"): "clay_3d",
    ("photo", "3d", "mono"): "clay_3d",
    ("photo", "3d", "color"): "recon_3d_photoreal",
}


def resolve_image_style_key(style_key: str | None) -> str:
    """Canonical preset key for any accepted alias; unknown -> default."""
    key = (style_key or "").strip().lower()
    if not key:
        return DEFAULT_IMAGE_STYLE
    key = LEGACY_ALIASES.get(key, key)
    return key if key in IMAGE_STYLE_PRESETS else DEFAULT_IMAGE_STYLE


def axes_for_style_key(style_key: str | None) -> dict[str, str]:
    """(color, medium, finish) axes for a style key or alias."""
    return dict(STYLE_AXES[resolve_image_style_key(style_key)])


def style_key_for_axes(color: str | None, medium: str | None, finish: str | None) -> str:
    """Canonical preset key for a (color, medium, finish) selection."""
    color_n = (color or "bw").strip().lower()
    medium_n = (medium or "2d").strip().lower()
    finish_n = (finish or "sketch").strip().lower()
    if color_n not in {"bw", "mono", "color"}:
        color_n = "bw"
    if finish_n not in {"sketch", "photo", "arcane"}:
        finish_n = "sketch"
    if finish_n == "arcane":
        medium_n = "blend"
    elif medium_n == "blend":
        medium_n = "3d" if finish_n == "photo" else "2d"
    elif medium_n not in {"2d", "3d"}:
        medium_n = "2d"
    return _AXIS_STYLE_TABLE.get((finish_n, medium_n, color_n), DEFAULT_IMAGE_STYLE)


def strip_known_style_positives(prompt: str) -> str:
    """Remove any preset style-positive already baked into a prompt.

    Shot prompts are compiled (and styled) at parse time; when the user
    changes the image type before rendering, the render-time style must
    win instead of stacking two contradictory style blocks (the old
    behaviour pinned every frame to sketch).
    """
    text = prompt or ""
    for preset in IMAGE_STYLE_PRESETS.values():
        pos = preset["positive"]
        text = text.replace(f"{pos}, ", "").replace(pos, "")
    return re.sub(r"\s+", " ", text).strip(" ,")


# Cross-frame continuity negatives, appended to every style preset. The
# letterbox/border terms stop the model framing the picture inside the
# canvas; the character/architecture terms push back on the most common
# continuity breaks between consecutive storyboard frames.
CONTINUITY_NEGATIVE = (
    "letterbox bars, black bars, white border, frame border, "
    "extra characters not in the scene, duplicate characters, "
    "missing main characters, character face morphing, costume change, "
    "inconsistent architecture, unrelated background, scene change"
)


def apply_image_style(prompt: str, style_key: str | None = None) -> tuple[str, str]:
    """Returns (styled_positive_prompt, negative_prompt) for the requested mode."""
    preset = IMAGE_STYLE_PRESETS[resolve_image_style_key(style_key)]
    negative = preset["negative"]
    if "letterbox bars" not in negative:
        negative = f"{negative}, {CONTINUITY_NEGATIVE}"
    return f"{preset['positive']}, {prompt}", negative
