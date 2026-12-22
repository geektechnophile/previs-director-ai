from __future__ import annotations

IMAGE_STYLE_PRESETS: dict[str, dict[str, str]] = {
    "sketch_line_drawing": {
        "label": "1. Sketch / Line Drawing",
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
    "photoreal_grayscale": {
        "label": "2. Photorealistic Grayscale Rendering",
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
        "label": "3. Photorealistic Monochrome Rendering",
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
    "recon_3d_photoreal": {
        "label": "4. 3D Photorealistic Reconstruction",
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
    "clay_3d": {
        "label": "5. 3D Clay Rendering",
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
}

DEFAULT_IMAGE_STYLE = "sketch_line_drawing"

# Safe aliases if any older script still sends legacy keys
LEGACY_ALIASES: dict[str, str] = {
    "storyboard": "sketch_line_drawing",
    "lineart": "sketch_line_drawing",
    "color_key": "photoreal_monochrome",
    "sketch_2d_bw": "sketch_line_drawing",
    "sketch_3d_bw": "clay_3d",
}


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
    resolved = LEGACY_ALIASES.get(style_key or "", style_key or DEFAULT_IMAGE_STYLE)
    preset = IMAGE_STYLE_PRESETS.get(resolved, IMAGE_STYLE_PRESETS[DEFAULT_IMAGE_STYLE])
    negative = preset["negative"]
    if "letterbox bars" not in negative:
        negative = f"{negative}, {CONTINUITY_NEGATIVE}"
    return f"{preset['positive']}, {prompt}", negative
