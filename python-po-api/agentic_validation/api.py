"""Run in the separate venv with Uvicorn on loopback port 5003."""
import hmac
import os
import tempfile
import asyncio
import logging
from time import monotonic
from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from typing import Literal

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile, Response
from pydantic import ValidationError

from . import config
from .ocr_engine import get_engine, concrete_models, model_exists
from .pipeline import DocumentError, extract
from .validation import Expected, validate
from .evidence_export import EvidenceArchive
from .stamp_evidence import StampEvidenceArchive, file_hash
from .assessment import FreightExpected, assess

app = FastAPI(title="Activiya Local Freight AI Pilot", version="3.0.5")
slot = Lock()
executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="agentic-ocr")
model_ready = False
log = logging.getLogger("uvicorn.error")


def initialize_model():
    global model_ready
    if not model_ready:
        start = monotonic()
        log.info("Local OCR model initialization started (%s, batch=%s, threads=%s, mkldnn=%s)", config.REC_PROFILE, config.REC_BATCH, config.THREADS, config.MKLDNN)
        get_engine()
        model_ready = True
        log.info("Local OCR models ready in %.2fs", monotonic()-start)


def extract_on_worker(path, supporting_document_type, include_evidence=False, archive_mode="stamp_signature", assessment=None):
    initialize_model()
    if assessment is not None:
        return assess(path, assessment)
    if include_evidence:
        archive = EvidenceArchive() if archive_mode == "full_debug" else StampEvidenceArchive(source_hash=file_hash(path))
        result = extract(path, supporting_document_type, evidence_archive=archive)
        return archive.finish(result)
    return extract(path, supporting_document_type)


async def on_worker(function, *args):
    task = asyncio.get_running_loop().run_in_executor(executor, function, *args)
    # Keep the upload and lock alive until native inference completes.
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.shield(task)
        raise


def authorize(key):
    if not config.API_KEY or not hmac.compare_digest(key, config.API_KEY):
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


@app.get("/health")
def health():
    return {"status": "running", "module": "agentic_freight", "vision_enabled": False, "local_evidence_enabled": config.LOCAL_EVIDENCE,
            "model_ready": model_ready, "busy": slot.locked(),
            "evidence_archive_available": True, "max_pages": config.MAX_PAGES, "max_process_pages": config.MAX_PROCESS_PAGES, "dynamic_page_detection": True, "parser_mode": "spatial_aliases" if config.SPATIAL_ENABLED else "universal_v2_2", "field_alias_schema": "3.0",
            "recognition_profile": config.REC_PROFILE,
            "recognition_model": concrete_models()[1], "recognition_batch_size": config.REC_BATCH,
            "cpu_threads": config.THREADS, "mkldnn": config.MKLDNN,
            "model_directories_present": all(model_exists(name) for name in concrete_models())}


@app.post("/warmup")
async def warmup(x_api_key: str = Header(default="")):
    authorize(x_api_key)
    if not slot.acquire(blocking=False):
        raise HTTPException(status_code=503, detail="OCR worker busy")
    try:
        await on_worker(initialize_model)
        return {"status": "ready"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"Model initialization failed: {type(exc).__name__}") from exc
    finally:
        slot.release()


async def process(invoice, supporting_document_type="auto", include_evidence=False, archive_mode="stamp_signature", assessment=None):
    if not slot.acquire(blocking=False):
        await invoice.close()
        raise HTTPException(status_code=503, detail="OCR already processing a document; retry later")
    path = None
    try:
        if not (invoice.filename or "").lower().endswith(".pdf"):
            raise HTTPException(status_code=422, detail="Only PDF documents are supported")
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            path = tmp.name
            count = 0
            while chunk := await invoice.read(1024 * 1024):
                count += len(chunk)
                if count > config.MAX_BYTES:
                    raise HTTPException(status_code=413, detail="PDF exceeds 20 MB")
                tmp.write(chunk)
        return await on_worker(extract_on_worker, path, supporting_document_type, include_evidence, archive_mode, assessment)
    except DocumentError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Extraction failed: {type(exc).__name__}") from exc
    finally:
        await invoice.close()
        if path and os.path.exists(path):
            os.unlink(path)
        slot.release()


@app.post("/api/agentic-freight/extract")
async def extract_document(
    invoice: UploadFile = File(...),
    supporting_document_type: Literal["auto", "receiving", "confirmation_email"] = Form("auto"),
    x_api_key: str = Header(default=""),
):
    authorize(x_api_key)
    return await process(invoice, supporting_document_type)


@app.post("/api/agentic-freight/validate")
async def validate_document(
    invoice: UploadFile = File(...),
    expected: str = Form(..., description="JSON with invoice_number, po_number, lr_number, freight_amount, supporting_document_type, and sender (email only) or trusted receiving_reference (optional)"),
    x_api_key: str = Header(default=""),
):
    authorize(x_api_key)
    try:
        values = Expected.model_validate_json(expected)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid expected JSON; supply identifiers as strings and confirmation_sender for email mode") from exc
    data = await process(invoice, values.supporting_document_type)
    data["validation"] = validate(data, values)
    return data


@app.post("/api/agentic-freight/evidence", response_class=Response,
          responses={200: {"description": "Evidence ZIP", "content": {"application/zip": {
              "schema": {"type": "string", "format": "binary"}}}}})
async def evidence_document(
    invoice: UploadFile = File(...),
    supporting_document_type: Literal["auto", "receiving", "confirmation_email"] = Form("auto"),
    archive_mode: Literal["stamp_signature", "full_debug"] = Form("stamp_signature"),
    x_api_key: str = Header(default=""),
):
    """Download stamp candidate PNGs and digital-signature text (or opt-in full debug)."""
    authorize(x_api_key)
    archive = await process(invoice, supporting_document_type, include_evidence=True, archive_mode=archive_mode)
    return Response(content=archive, media_type="application/zip", headers={
        "Content-Disposition": 'attachment; filename="freight_evidence.zip"',
        "Cache-Control": "no-store",
    })

@app.post("/api/agentic-freight/assess")
async def assess_document(
    invoice: UploadFile = File(...),
    expected: str = Form(..., description="JSON with invoice_number, po_number, lr_number, freight_amount (approved a_amount before GST), vendor_code, site_code (strings)"),
    x_api_key: str = Header(default=""),
):
    """One-pass data comparison and compact private stamp/signature evidence."""
    authorize(x_api_key)
    try:
        values = FreightExpected.model_validate_json(expected)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid expected freight data") from exc
    return await process(invoice, assessment=values)
