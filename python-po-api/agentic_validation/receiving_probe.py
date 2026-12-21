"""Local selected-page OCR crop diagnostic. No API, model download or database writes."""

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageOps


def scale_polygon(polygon, original_size, target_size):
    """Use the rendered raster sizes, irrespective of PDF page rotation."""
    if len(polygon) != 4:
        raise ValueError("Expected a four-point OCR polygon")

    sx = target_size[0] / original_size[0]
    sy = target_size[1] / original_size[1]
    points = [(float(x) * sx, float(y) * sy) for x, y in polygon]

    if not all(math.isfinite(x) and math.isfinite(y) for x, y in points):
        raise ValueError("Invalid polygon coordinates")

    # Paddle's four points are expected in TL, TR, BR, BL order.
    edges = []
    for i in range(4):
        a, b, c = points[i], points[(i + 1) % 4], points[(i + 2) % 4]
        edges.append((b[0]-a[0])*(c[1]-b[1]) - (b[1]-a[1])*(c[0]-b[0]))

    if not (all(x > 0 for x in edges) or all(x < 0 for x in edges)):
        raise ValueError("Invalid or degenerate quadrilateral")
    return points


def padded_crop(image, points, x_margin, y_margin):
    x1 = max(0, math.floor(min(x for x, _ in points) - x_margin))
    y1 = max(0, math.floor(min(y for _, y in points) - y_margin))
    x2 = min(image.width, math.ceil(max(x for x, _ in points) + x_margin))
    y2 = min(image.height, math.ceil(max(y for _, y in points) + y_margin))

    if x2 <= x1 or y2 <= y1:
        raise ValueError("OCR polygon outside of image")
    return image.crop((x1, y1, x2, y2))


def rectified_crop(image, points):
    """Straighten the entire OCR quadrilateral before recognizing it again."""
    tl, tr, br, bl = points
    width = (math.dist(tl, tr) + math.dist(bl, br)) / 2
    height = (math.dist(tl, bl) + math.dist(tr, br)) / 2

    if width < 12 or height < 6:
        raise ValueError("OCR text region is too small")

    # A little extra vertical padding helps preserve tall handwritten strokes.
    cx = sum(x for x, _ in points) / 4
    cy = sum(y for _, y in points) / 4
    expanded = [(cx + (x-cx)*1.12, cy + (y-cy)*1.12) for x, y in points]
    expanded = [
        (min(max(x, 0), image.width - 1), min(max(y, 0), image.height - 1))
        for x, y in expanded
    ]
    tl, tr, br, bl = expanded
    scale = min(1.0, 1000 / (width * 1.12), 600 / (height * 1.12))
    size = (max(1, round(width * 1.12 * scale)), max(1, round(height * 1.12 * scale)))

    # Pillow QUAD source order: upper-left, lower-left, lower-right, upper-right.
    quad = tuple(value for point in (tl, bl, br, tr) for value in point)
    patch = image.transform(size, Image.Transform.QUAD, quad, Image.Resampling.BICUBIC)
    patch = ImageOps.autocontrast(ImageOps.grayscale(patch)).convert("RGB")
    return ImageOps.expand(patch, border=18, fill="white")


def run_ocr(image, label, recognize):
    started = perf_counter()
    print(f"{label}: OCR started ({image.width}x{image.height})", flush=True)
    lines = recognize(image)
    print(f"{label}: OCR completed in {perf_counter()-started:.2f}s", flush=True)
    print(json.dumps(lines, ensure_ascii=True, indent=2), flush=True)
    return lines


def run_worker(pdf, output_dir, page_number=None):
    import pymupdf

    from . import config
    from .local_evidence import REFERENCE, date_candidates
    from .ocr_engine import concrete_models, get_engine, recognize
    from .pipeline import render

    started = perf_counter()
    output = Path(output_dir).resolve()
    output.mkdir(parents=True, exist_ok=True)

    with pymupdf.open(pdf) as document:
        if document.needs_pass or not 1 <= len(document) <= config.MAX_PAGES:
            raise ValueError(f"Expected a readable PDF with 1 to {config.MAX_PAGES} pages")
        # Default to the final page for diagnostic convenience only.
        page_number = len(document) if page_number is None else page_number
        if not 1 <= page_number <= len(document):
            raise ValueError(f"Page number must be between 1 and {len(document)}")
        initial = render(document[page_number - 1])
        high = render(document[page_number - 1], 2400)

    print(f"Models: {concrete_models()}, threads: {config.THREADS}", flush=True)
    print("Initializing installed local models only...", flush=True)
    init = perf_counter()
    get_engine()
    print(f"Model init: {perf_counter()-init:.2f}s", flush=True)
    lines = run_ocr(initial, f"Page {page_number} initial", recognize)

    print("Date candidates:", json.dumps(date_candidates(lines, config.MIN_SCORE)), flush=True)
    targets = []

    for line in lines:
        match = REFERENCE.search(line["text"].strip())
        # This lower score selects a crop only, never a validated field.
        if match and line["score"] >= 0.55 and any(c.isdigit() for c in match.group(1)):
            try:
                points = scale_polygon(line["polygon"], initial.size, high.size)
                targets.append((line, points))
            except ValueError:
                continue

    if targets:
        line, points = max(targets, key=lambda item: item[0]["score"])
        print("Reference crop source:", json.dumps(line, ensure_ascii=True), flush=True)

        text_height = (math.dist(points[0], points[3]) + math.dist(points[1], points[2])) / 2
        raw = padded_crop(high, points, 0.45 * text_height, 0.35 * text_height)
        raw.thumbnail((1200, 800))
        straight = rectified_crop(high, points)

        raw.save(output / "reference_original.png")
        straight.save(output / "reference_rectified.png")

        run_ocr(raw, "Original reference crop", recognize)
        run_ocr(straight, "Rectified reference crop", recognize)
    else:
        print("No labelled reference region found; no reference was inferred.", flush=True)

    # Save a local view of the area surrounding the recognized DELHI token.
    # This is only a hint for visual inspection; it does not establish a stamp.
    city_lines = [line for line in lines
                  if line["text"].strip().upper() == "DELHI" and line["score"] >= config.MIN_SCORE]

    if city_lines:
        line = max(city_lines, key=lambda item: item["score"])
        try:
            points = scale_polygon(line["polygon"], initial.size, high.size)
            patch = padded_crop(high, points, high.width * 0.10, high.height * 0.10)
            patch.save(output / "receiving_delhi_region.png")
        except ValueError:
            print("DELHI region coordinates unavailable.", flush=True)

    print(f"Local diagnostic crops: {output}", flush=True)
    print(f"Total elapsed: {perf_counter()-started:.2f}s", flush=True)
    print("Diagnostic only. No reference, stamp, signature or approval has been confirmed.", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Diagnose the handwritten receiving page locally.")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--page", type=int, help="Page to diagnose (defaults to final page)")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    if not 5 <= args.timeout <= 600:
        parser.error("timeout must be between 5 and 600 seconds")

    if args.worker:
        run_worker(args.pdf, args.output_dir, args.page)
        return

    command = [
        sys.executable, "-u", "-m", "agentic_validation.receiving_probe",
        "--worker", "--pdf", args.pdf, "--output-dir", args.output_dir,
        "--timeout", str(args.timeout),
    ]

    if args.page is not None:
        command.extend(["--page", str(args.page)])

    try:
        result = subprocess.run(command, timeout=args.timeout, check=False)
        raise SystemExit(result.returncode)
    except subprocess.TimeoutExpired:
        print(f"Diagnostic stopped after {args.timeout} seconds. No result was assumed.", flush=True)
        raise SystemExit(124)


if __name__ == "__main__":
    main()
