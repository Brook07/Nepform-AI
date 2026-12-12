"""Create deterministic image-quality variants of the bundled synthetic sample."""

from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "fixtures/ocr_variants"


def main() -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    sources = [
        ("synthetic_citizenship", "synthetic_citizenship.png", "synthetic_citizenship_ground_truth.txt"),
        ("synthetic_digit_citizenship", "synthetic_digit_citizenship.png", "synthetic_digit_citizenship_ground_truth.txt"),
    ]
    manifest = []
    generated_names = set()
    for sample_prefix, filename, ground_truth in sources:
        image = cv2.imread(str(ROOT / "fixtures" / filename), cv2.IMREAD_COLOR)
        if image is None:
            raise RuntimeError(f"Could not read synthetic source image: {filename}")
        height, width = image.shape[:2]
        center = (width / 2, height / 2)
        rotation = cv2.getRotationMatrix2D(center, 2.5, 1.0)
        rotated = cv2.warpAffine(image, rotation, (width, height), borderValue=(255, 255, 255))
        perspective = np.float32([[0, 0], [width - 1, 0], [0, height - 1], [width - 1, height - 1]])
        skewed = perspective.copy()
        skewed[0] += (width * 0.025, height * 0.015)
        skewed[1] += (-width * 0.015, height * 0.025)
        transform = cv2.getPerspectiveTransform(perspective, skewed)
        skewed_image = cv2.warpPerspective(image, transform, (width, height), borderValue=(255, 255, 255))
        rng = np.random.default_rng(20261212)
        noise = rng.normal(0, 8, image.shape).astype(np.int16)
        noisy = np.clip(image.astype(np.int16) + noise, 0, 255).astype(np.uint8)
        variants = {
            "rotated_2_5deg": (rotated, "global rotation, 2.5 degrees"),
            "perspective_skew": (skewed_image, "synthetic perspective skew"),
            "low_light": (np.clip(image.astype(np.float32) * 0.52, 0, 255).astype(np.uint8), "reduced illumination"),
            "gaussian_blur": (cv2.GaussianBlur(image, (7, 7), 1.6), "blurred text edges"),
            "low_contrast": (cv2.convertScaleAbs(image, alpha=0.58, beta=65), "reduced foreground/background contrast"),
            "gaussian_noise": (noisy, "deterministic Gaussian pixel noise"),
        }
        manifest.append({
            "sample_id": f"{sample_prefix}_clean", "source_id": sample_prefix,
            "image": filename, "ground_truth": ground_truth, "quality": "clean",
        })
        for name, (variant, quality) in variants.items():
            generated_name = f"{sample_prefix}__{name}.png"
            generated_names.add(generated_name)
            if not cv2.imwrite(str(OUTPUT / generated_name), variant):
                raise RuntimeError(f"Could not write generated variant: {generated_name}")
            manifest.append({
                "sample_id": f"{sample_prefix}_{name}", "source_id": sample_prefix,
                "image": f"ocr_variants/{generated_name}",
                "ground_truth": ground_truth, "quality": quality,
            })
    # Remove only stale generator-owned image variants from this dedicated folder.
    for prior in OUTPUT.glob("*.png"):
        if prior.name not in generated_names:
            prior.unlink()
    (ROOT / "fixtures/ocr_dataset_synthetic.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Wrote {len(variants)} deterministic synthetic variants and a {len(manifest)}-image manifest under {ROOT / 'fixtures'}")


if __name__ == "__main__":
    main()
