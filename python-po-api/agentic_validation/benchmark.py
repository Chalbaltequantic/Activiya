"""Bounded, local benchmark of one PDF page. Does not start a web API."""
import argparse
import subprocess
import sys
from time import perf_counter


def run_worker(pdf, page_number, role="auto"):
    import pymupdf

    from . import config
    from .ocr_engine import get_engine, recognize, concrete_models
    from .pipeline import render, crop_number, classify_scan
    from .local_evidence import inspect_scan
    import json

    print(f"Profile: {config.REC_PROFILE}, model: {concrete_models()[1]}, "
          f"batch: {config.REC_BATCH}, threads: {config.THREADS}, oneDNN: {config.MKLDNN}", flush=True)
    with pymupdf.open(pdf) as document:
        if document.needs_pass or not 1 <= page_number <= len(document):
            raise ValueError("Unreadable PDF or invalid page number")
        image = render(document[page_number - 1])
    start = perf_counter()
    get_engine()
    print(f"Model init: {perf_counter()-start:.2f} seconds", flush=True)
    print(f"Page {page_number}: OCR started ({image.width}x{image.height})", flush=True)
    start = perf_counter()
    lines = recognize(image)
    print(f"Page {page_number}: OCR completed in {perf_counter()-start:.2f}s; lines: {len(lines)}", flush=True)
    detected, result = classify_scan(lines)
    print("Detected page type:", detected, flush=True)
    role = detected if role == "auto" else role
    if role == "lr":
        print("LR candidate:", result.get("lr_number"), flush=True)
        print("LR field method:", result.get("method"), flush=True)
    if role in ("lr", "receiving", "unknown"):
        with pymupdf.open(pdf) as document:
            page = document[page_number - 1]
            evidence = inspect_scan(
                image, lines, config.MIN_SCORE,
                lambda box: crop_number(page, image, box),
                lambda patch, phase: recognize(patch),
                receiving=role in ("receiving", "unknown"),
            )
        print("Local image evidence:", json.dumps(evidence, indent=2, ensure_ascii=False), flush=True)
        print(f"Page OCR and evidence: {perf_counter()-start:.2f}s", flush=True)
    print("Benchmark only; this is not document validation.", flush=True)


def main():
    parser = argparse.ArgumentParser(description="Time one local PDF page in a bounded subprocess.")
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--page", type=int, required=True)
    parser.add_argument("--role", choices=("auto", "lr", "receiving", "invoice", "confirmation_email"), default="auto")
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.worker:
        run_worker(args.pdf, args.page, args.role)
        return
    if args.timeout < 5:
        parser.error("timeout must be at least 5 seconds")
    command = [sys.executable, "-u", "-m", "agentic_validation.benchmark", "--worker",
               "--pdf", args.pdf, "--page", str(args.page), "--role", args.role]
    try:
        result = subprocess.run(command, timeout=args.timeout, check=False)
        raise SystemExit(result.returncode)
    except subprocess.TimeoutExpired:
        print(f"Benchmark stopped after {args.timeout} seconds. No result was assumed.", flush=True)
        raise SystemExit(124)


if __name__ == "__main__":
    main()
