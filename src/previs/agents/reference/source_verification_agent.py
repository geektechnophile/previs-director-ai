from __future__ import annotations

from urllib.parse import urlparse

TRUSTED_TIER_DOMAINS = (".gov", ".edu", "iso.org", "ieee.org", "nasa.gov")


class SourceVerificationAgent:
    """Scores source reliability and records attribution/license metadata."""

    def score_source(self, uri: str, source_type: str = "web", license_info: str = "unknown") -> dict[str, object]:
        host = (urlparse(uri).netloc or "").lower()
        if source_type in {"manufacturer_datasheet", "cad_spec"}:
            score = 0.95
        elif any(host.endswith(d) or d in host for d in TRUSTED_TIER_DOMAINS):
            score = 0.90
        elif source_type == "technical_document":
            score = 0.80
        else:
            score = 0.55
        return {
            "uri": uri,
            "host": host,
            "source_type": source_type,
            "reliability_score": score,
            "license": license_info,
            "verified": score >= 0.75,
        }
