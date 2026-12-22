"""Bundled sourced material density table (kg/m^3).

Values are standard handbook-typical densities for common materials
(e.g. Callister & Rethwisch / MatWeb typical values), used by the static
physics checks when an asset carries no measured/sourced density
property of its own. Lookup is by material-name / category keyword;
anything not matched falls back to the clearly-labelled category
estimate in SimulationAgent, never to a silent guess presented as data.
"""

from __future__ import annotations

import re

# keyword (lowercase substring) -> (density kg/m^3, source label)
SOURCED_DENSITIES: dict[str, tuple[float, str]] = {
    "stainless steel": (7900.0, "stainless steel typical (handbook)"),
    "carbon steel": (7850.0, "carbon steel typical (handbook)"),
    "steel": (7850.0, "steel typical (handbook)"),
    "cast iron": (7200.0, "cast iron typical (handbook)"),
    "iron": (7870.0, "iron typical (handbook)"),
    "aluminium": (2700.0, "aluminium typical (handbook)"),
    "aluminum": (2700.0, "aluminium typical (handbook)"),
    "copper": (8960.0, "copper typical (handbook)"),
    "brass": (8500.0, "brass typical (handbook)"),
    "bronze": (8800.0, "bronze typical (handbook)"),
    "titanium": (4500.0, "titanium typical (handbook)"),
    "lead": (11340.0, "lead typical (handbook)"),
    "gold": (19300.0, "gold typical (handbook)"),
    "silver": (10490.0, "silver typical (handbook)"),
    "zinc": (7140.0, "zinc typical (handbook)"),
    "tin": (7310.0, "tin typical (handbook)"),
    "glass": (2500.0, "soda-lime glass typical (handbook)"),
    "concrete": (2400.0, "concrete typical (handbook)"),
    "brick": (1920.0, "clay brick typical (handbook)"),
    "granite": (2700.0, "granite typical (handbook)"),
    "marble": (2700.0, "marble typical (handbook)"),
    "stone": (2650.0, "building stone typical (handbook)"),
    "oak": (720.0, "oak typical (handbook)"),
    "pine": (510.0, "pine typical (handbook)"),
    "plywood": (600.0, "plywood typical (handbook)"),
    "balsa": (160.0, "balsa typical (handbook)"),
    "leather": (860.0, "leather typical (handbook)"),
    "abs": (1050.0, "ABS polymer typical (handbook)"),
    "polycarbonate": (1200.0, "polycarbonate typical (handbook)"),
    "plastic": (1050.0, "generic plastic (ABS-typical, handbook)"),
    "rubber": (1100.0, "rubber typical (handbook)"),
    "silicone": (1100.0, "silicone typical (handbook)"),
    "water": (1000.0, "water 4degC (reference)"),
    "human": (1050.0, "human body average (handbook)"),
    "tissue": (1050.0, "soft tissue typical (handbook)"),
    "cotton": (400.0, "cotton fabric bulk typical (handbook)"),
    "cloth": (400.0, "woven cloth bulk typical (handbook)"),
}


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def lookup_sourced_density(text: str) -> tuple[float, str] | None:
    """First table hit for a material/category string, or None.

    Matching is token-phrase based (not raw substring) so e.g. "iron"
    does not fire inside "environmental" and "tin" not inside "routine".
    Longer phrases are matched first so "stainless steel" wins over
    "steel" and "cast iron" over "iron".
    """
    tokens = _tokens(text)
    if not tokens:
        return None
    for keyword in sorted(SOURCED_DENSITIES, key=lambda k: (-len(k.split()), -len(k))):
        kw_tokens = _tokens(keyword)
        n = len(kw_tokens)
        if any(tokens[i : i + n] == kw_tokens for i in range(len(tokens) - n + 1)):
            value, label = SOURCED_DENSITIES[keyword]
            return value, label
    return None
