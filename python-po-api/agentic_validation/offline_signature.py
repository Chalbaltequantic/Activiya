"""Local Poppler signature check, with optional administrator-managed NSS trust."""
import os
import re
import shutil
import subprocess
from pathlib import Path

from . import config


def parse_pdfsig(output, field_names):
    sections = re.split(r"(?m)^Signature #\d+:", output)[1:]
    wanted = set(field_names)
    records = []
    for section in sections:
        field = re.search(r"(?m)^\s*-\s*Signature Field Name:\s*(.+?)\s*$", section)
        if not field or field.group(1) not in wanted:
            continue
        status = re.search(r"(?m)^\s*-\s*Signature Validation:\s*(.+?)\s*$", section)
        certificate = re.search(r"(?m)^\s*-\s*Certificate Validation:\s*(.+?)\s*$", section)
        records.append({"field": field.group(1), "validation": status.group(1) if status else None,
                        "certificate_validation": certificate.group(1) if certificate else None,
                        "entire_document_signed": bool(re.search(r"(?m)^\s*-\s*Total document signed\s*$", section))})
    complete = bool(wanted) and len(records) == len(wanted) and {r["field"] for r in records} == wanted
    if not records:
        state = "unavailable"
    elif any(r["validation"] in ("Signature is Invalid.", "Digest Mismatch.") for r in records):
        state = "integrity_failed"
    elif complete and all(r["validation"] == "Signature is Valid." and r["entire_document_signed"] for r in records):
        state = "integrity_valid"
    else:
        state = "not_verified"
    certs = [str(r["certificate_validation"] or "").lower().rstrip(".") for r in records]
    if any(c in ("certificate has expired", "certificate is expired", "certificate is revoked",
                 "certificate has been revoked", "certificate is invalid") for c in certs):
        trust = "invalid"
    elif any(c in ("certificate isn't trusted", "certificate is not trusted",
                   "certificate issuer isn't trusted", "certificate issuer is not trusted",
                   "certificate issuer is unknown") for c in certs):
        trust = "untrusted"
    elif complete and all(c == "certificate is trusted" for c in certs):
        trust = "locally_trusted"
    else:
        trust = "not_verified"
    return {"status": state, "fields": records, "certificate_trust": trust,
            "online_revocation_checked": False,
            "note": "Local byte integrity and configured trust only; online revocation and signer authorization are not verified."}


def verify_integrity(path, field_names):
    def unavailable(status):
        return {"status": status, "fields": [], "certificate_trust": "not_verified",
                "online_revocation_checked": False}
    if not field_names:
        return unavailable("not_applicable")
    if not config.PDFSIG_ENABLED:
        return unavailable("disabled")
    binary = shutil.which(config.PDFSIG_BINARY)
    if not binary:
        return unavailable("unavailable")
    args = [binary, "-no-ocsp"]
    trust_dir = config.PDFSIG_NSS_DIR
    if trust_dir and Path(trust_dir).is_dir():
        args += ["-nssdir", trust_dir]
    else:
        # Without an administrator-provisioned trust store, verify bytes only.
        args += ["-nocert"]
    # No AIA fetching or online OCSP. Run against the original unmodified PDF.
    try:
        result = subprocess.run(args + [str(path)], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=20,
                                env={**os.environ, "LC_ALL": "C"}, check=False)
        outcome = parse_pdfsig(result.stdout, field_names)
        if result.returncode != 0 and outcome["status"] != "integrity_failed" and outcome["certificate_trust"] not in ("invalid", "untrusted"):
            return unavailable("unavailable")
        if result.returncode != 0 and outcome["status"] == "integrity_valid":
            outcome["status"] = "not_verified"
        if not trust_dir or not Path(trust_dir).is_dir():
            outcome["certificate_trust"] = "not_verified"
        return outcome
    except (OSError, subprocess.TimeoutExpired):
        return unavailable("unavailable")
