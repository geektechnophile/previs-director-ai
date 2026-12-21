from __future__ import annotations

from previs.agents.image_styles import apply_image_style


def build_master_sheet_prompt(
    *,
    asset_name: str,
    domain: str,
    category: str,
    description: str = "",
    image_style: str = "sketch_line_drawing",
) -> tuple[str, str]:
    """Builds a strict, category-specific multi-view master reference sheet prompt."""
    name_l = asset_name.lower()
    cat_l = (category or "").lower()
    dom_l = (domain or "").lower()

    # Base anti-defect negative prompt applied to every master sheet
    base_neg = (
        "blurry, cropped, out of frame, watermark, gibberish text, duplicate overlapping limbs, "
        "low resolution, messy background"
    )

    # 1. HUMAN / CHARACTER — Always fully clothed, natural skin, 4-view turnaround
    if dom_l == "biological" or "entity" in cat_l or "human" in cat_l or "character" in cat_l:
        costume = description.strip() or (
            "fully clothed in modern practical urban attire, structured dark jacket, fitted shirt, "
            "long trousers, boots, natural realistic face, hair, and skin"
        )
        body_prompt = (
            f"professional film production character master reference sheet of {asset_name}, "
            f"4-view orthographic full-body turnaround laid out side-by-side on a single clean sheet: "
            f"FRONT VIEW, LEFT SIDE PROFILE, RIGHT SIDE PROFILE, BACK VIEW, standing straight in neutral A-pose, "
            f"equal height alignment lines, {costume}, clean crisp features, realistic human proportions"
        )
        extra_neg = (
            "nude, naked, bare skin torso, anatomical mannequin, muscle diagram, ecorshe, shirtless, "
            "underwear, lingerie, mannequin doll, faceless, bald dummy, NSFW"
        )

    # 2. ENVIRONMENT / LOCATION — Multi-angle + top-down floor plan
    elif dom_l == "environmental" or "environment" in cat_l or "location" in cat_l:
        body_prompt = (
            f"professional film production environment master reference sheet for {asset_name}, "
            f"multi-panel architectural layout sheet showing: WIDE ESTABLISHING VIEW, OPPOSITE REVERSE ANGLE, "
            f"SIDE ELEVATION, and TOP-DOWN FLOOR PLAN LAYOUT with spatial proportion markers and scale cues, "
            f"{description or 'consistent architectural structure, clear lighting zones, accurate perspective'}"
        )
        extra_neg = "single cramped close-up, floating geometry, impossible architecture, distorted horizon"

    # 3. VEHICLE — 4-view orthographic blueprint layout
    elif "vehicle" in cat_l or any(k in name_l for k in ("crawler", "car", "bike", "truck", "ship", "drone")):
        body_prompt = (
            f"professional industrial design vehicle master reference sheet of {asset_name}, "
            f"4-view orthographic technical turnaround on a clean sheet: "
            f"FRONT VIEW, SIDE ELEVATION, REAR VIEW, TOP-DOWN PLAN VIEW with proportion grid lines, "
            f"{description or 'consistent mechanical paneling, chassis symmetry, clear silhouette'}"
        )
        extra_neg = "perspective distortion, inconsistent wheel count, single cropped angle"

    # 4. PROP / OBJECT — 4-view orthographic product sheet + homonym guards
    else:
        anti_homonym_hint = ""
        extra_neg = "single tilted angle only, missing back view, cut off edges"
        if "drive" in name_l:
            anti_homonym_hint = (
                "palm-sized handheld electronic data storage device, futuristic gold metallic USB/neural drive stick "
                "with etched circuit seams and connector pins, "
            )
            extra_neg += ", car, automobile, vehicle, wheels, vintage car, road, steering wheel"
        elif "watch" in name_l or "smartwatch" in name_l:
            anti_homonym_hint = "rugged wristwatch with visible cracked glass screen and wrist strap, "

        body_prompt = (
            f"professional film prop master reference sheet of {anti_homonym_hint}{asset_name}, "
            f"4-view orthographic product turnaround on a clean neutral sheet: "
            f"FRONT VIEW, BACK VIEW, SIDE PROFILE, TOP-DOWN VIEW with dimension indicator arrows, "
            f"{description or 'accurate physical scale, crisp surface detail, consistent silhouette across all views'}"
        )

    styled_pos, style_neg = apply_image_style(body_prompt, image_style)
    combined_neg = ", ".join(p for p in (style_neg, base_neg, extra_neg) if p)
    return styled_pos, combined_neg
