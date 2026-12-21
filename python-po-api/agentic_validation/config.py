"""Configuration for the independent local OCR service."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env.agentic")
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

API_KEY = os.getenv("AGENTIC_API_KEY", "")
MODEL_DIR = Path(os.getenv("AGENTIC_MODEL_DIR", str(ROOT / "models_agentic")))
VISION = False  # legacy flag retained for compatibility; no external model calls
LOCAL_EVIDENCE = os.getenv("AGENTIC_LOCAL_EVIDENCE", "0") == "1"
THREADS = max(1, min(4, int(os.getenv("AGENTIC_CPU_THREADS", "2"))))
REC_PROFILE = os.getenv("AGENTIC_REC_PROFILE", "mobile").strip().lower()
if REC_PROFILE not in ("mobile", "server"):
    raise ValueError("AGENTIC_REC_PROFILE must be mobile or server")
REC_BATCH = max(1, min(8, int(os.getenv("AGENTIC_REC_BATCH", "4"))))
MKLDNN = os.getenv("AGENTIC_MKLDNN", "0") == "1"
MIN_SCORE = float(os.getenv("AGENTIC_MIN_OCR_SCORE", "0.90"))
MAX_BYTES = 20 * 1024 * 1024
# A resource limit, not a required page count. Every PDF from 1 to MAX_PAGES is accepted.
MAX_PAGES = int(os.getenv("AGENTIC_MAX_PAGES", "40"))
if MAX_PAGES < 1:
    raise ValueError("AGENTIC_MAX_PAGES must be a positive integer")

# Process only the first N pages, preserving the signed original PDF.
MAX_PROCESS_PAGES = int(os.getenv("AGENTIC_MAX_PROCESS_PAGES", "4"))
if MAX_PROCESS_PAGES < 1:
    raise ValueError("AGENTIC_MAX_PROCESS_PAGES must be a positive integer")

# Optional trusted local reference crops and offline PDF byte-integrity check.
STAMP_REFERENCE_DIR = os.getenv("AGENTIC_STAMP_REFERENCE_DIR", "")
PDFSIG_ENABLED = os.getenv("AGENTIC_PDFSIG_ENABLED", "0") == "1"
PDFSIG_BINARY = os.getenv("AGENTIC_PDFSIG_BINARY", "pdfsig")
PDFSIG_NSS_DIR = os.getenv("AGENTIC_PDFSIG_NSS_DIR", "")

# New spatial layer may be disabled for an immediate V2.2 comparison.
SPATIAL_ENABLED = os.getenv("AGENTIC_SPATIAL_ENABLED", "1") == "1"

# Trial-only: run at most one extra two-pass OCR on an incomplete native invoice.
NATIVE_OCR_FALLBACK = os.getenv("AGENTIC_NATIVE_OCR_FALLBACK", "0") == "1"
