"""Labelled critic evaluation (roadmap item 10).

The Pillow critic is a *technical validity* checker (decodable PNG,
sufficient dimensions, visible structure/detail). This synthetic labelled
set encodes that scope by construction: compliant frames are labelled
good; blank/tiny/corrupt/blurred/low-contrast frames are labelled
defective. Metrics published in docs/evaluation.md are computed here:

- false-pass rate on defective frames (must be 0)
- agreement with construction labels (floor enforced in CI)

Semantic defects (wrong subject, bad anatomy, style drift) are out of
scope for the Pillow critic by design — those require the VLM profile,
whose human-agreement remains unmeasured and is stated as such.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from previs.agents.workers import VisualCriticWorker


def _structured_card(size=(1152, 648)) -> Image.Image:
    img = Image.new("RGB", size, (36, 44, 66))
    draw = ImageDraw.Draw(img)
    for i in range(14):
        x, y = (i * 173) % size[0], (i * 97) % size[1]
        color = ((i * 61) % 210 + 30, (i * 89) % 210 + 30, (i * 37) % 210 + 30)
        if i % 3 == 0:
            draw.rectangle([x, y, x + 160, y + 90], outline=color, width=4)
        elif i % 3 == 1:
            draw.ellipse([x, y, x + 130, y + 110], outline=color, width=4)
        else:
            draw.line([(x, y), (x + 140, y + 80), (x + 40, y + 140)], fill=color, width=5)
    draw.rectangle([0, size[1] - 120, size[0], size[1]], fill=(12, 14, 24))
    draw.text((30, size[1] - 90), "STORYBOARD FRAME", fill=(255, 220, 120))
    return img


def _labelled_cases(tmp_path: Path) -> dict[str, tuple[Path, bool]]:
    """name -> (path, human_label_good)."""

    cases: dict[str, tuple[Path, bool]] = {}

    def save(name: str, img: Image.Image, good: bool) -> None:
        path = tmp_path / f"{name}.png"
        img.save(path)
        cases[name] = (path, good)

    save("good_structured", _structured_card(), True)
    save("good_structured_small_ok", _structured_card((640, 360)), True)
    save("blank_solid", Image.new("RGB", (1152, 648), (90, 90, 90)), False)
    save("tiny_structured", _structured_card((96, 54)), False)
    save("blurred_card", _structured_card().filter(ImageFilter.GaussianBlur(radius=9)), False)
    # Near-uniform low-contrast gradient.
    grad = Image.new("RGB", (1152, 648))
    px = grad.load()
    for y in range(0, 648, 8):
        for x in range(0, 1152, 8):
            v = 100 + (x // 64)
            for dy in range(8):
                for dx in range(8):
                    if x + dx < 1152 and y + dy < 648:
                        px[x + dx, y + dy] = (v, v, v)
    save("low_contrast_gradient", grad, False)

    corrupt = tmp_path / "corrupt.png"
    corrupt.write_bytes(b"\x89PNG\r\n\x1a\n" + b"not-really-a-png" * 40)
    cases["corrupt_payload"] = (corrupt, False)

    truncated = tmp_path / "truncated.png"
    good_bytes = bytearray()
    import io

    buf = io.BytesIO()
    _structured_card((640, 360)).save(buf, format="PNG")
    good_bytes = buf.getvalue()
    truncated.write_bytes(good_bytes[: max(60, len(good_bytes) // 3)])
    cases["truncated_png"] = (truncated, False)
    return cases


def test_critic_labelled_set_metrics(tmp_path: Path):
    critic = VisualCriticWorker()
    cases = _labelled_cases(tmp_path)
    false_passes: list[str] = []
    false_fails: list[str] = []
    for name, (path, labelled_good) in cases.items():
        result = critic.evaluate(path)
        if labelled_good and not result.passed:
            false_fails.append(f"{name} (score={result.score}, defect={result.defect_reason})")
        if not labelled_good and result.passed:
            false_passes.append(f"{name} (score={result.score})")

    total = len(cases)
    agreement = (total - len(false_passes) - len(false_fails)) / total
    # Accuracy budgets (docs/evaluation.md): zero false-passes on the
    # technical-validity defective set; near-perfect agreement overall.
    assert false_passes == [], f"critic false-passed defective frames: {false_passes}"
    assert agreement >= 0.85, f"critic agreement {agreement:.2f} below floor; false_fails={false_fails}"
    assert total >= 8
