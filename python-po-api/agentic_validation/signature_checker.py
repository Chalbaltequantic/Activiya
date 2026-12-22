"""Freight-only PDF signature evidence extraction. No PO/GRN changes."""
import re
from datetime import datetime
from pathlib import Path
import pymupdf


def visible_signature_details(raw):
    """Extract the displayed name/date only; never treat display text as proof."""
    marker = re.search(r'\b(?:digitally\s+(?:signed|authenticated)|electronically\s+signed)\b(?:\s+by\b)?', raw, re.I)
    if marker and re.search(r'\b(?:not|never)\s*$', raw[max(0, marker.start()-24):marker.start()], re.I):
        marker = None
    result = {
        'visible_signature_text': bool(marker),
        'signer_name': None,
        'signed_at': None,
        'signature_text': None,
    }
    if not marker:
        return result
    # Keep the signature appearance bounded, so ordinary invoice dates do not
    # become signing dates. A multiline name is allowed before a Date label.
    visible = raw[marker.start():marker.start()+220]
    name = re.search(
        r'(?:digitally\s+(?:signed|authenticated)|electronically\s+signed)\s+by\s+([A-Za-z][A-Za-z .\'\-\r\n]{1,100}?)'
        r'\s*(?=Date(?:\s*&\s*Time)?\s*:|20\d{2}[./-]\d{2})',
        visible, re.I,
    )
    if not name:
        name = re.search(r'(?:digitally\s+(?:signed|authenticated)|electronically\s+signed)\s+by\s+([A-Za-z][A-Za-z .\'\-]{1,55})', visible, re.I)
    if name:
        person = ' '.join(name.group(1).split())
        person = re.split(r'\b(?:authori[sz]ed signatory|signature|for and on behalf|date)\b', person, maxsplit=1, flags=re.I)[0].strip()
        result['signer_name'] = person or None
    date = re.search(
        r'(?:Date\s*:\s*)?(20\d{2})[./-](\d{2})[./-](\d{2})\s+(\d{2}:\d{2}:\d{2})'
        r"(?:\s*(AM|PM))?(?:\s*(?:Z|[+-]\d{2}(?::|'?)[0-5]\d'?))?",
        visible, re.I,
    )
    if date:
        try:
            clock = date.group(4)
            if date.group(5):
                clock = datetime.strptime(clock + ' ' + date.group(5).upper(), '%I:%M:%S %p').strftime('%H:%M:%S')
            result['signed_at'] = datetime.fromisoformat(f'{date.group(1)}-{date.group(2)}-{date.group(3)}T{clock}').isoformat()
        except ValueError:
            pass
    else:
        date = re.search(r'Date(?:\s*&\s*Time)?\s*:\s*(\d{1,2}[-/.]\d{1,2}[-/.]20\d{2})\s+(\d{2}:\d{2}:\d{2})(?:\s+IST)?',visible,re.I)
        if date:
            try:
                result['signed_at']=datetime.strptime(date.group(1).replace('/','-').replace('.','-')+' '+date.group(2),'%d-%m-%Y %H:%M:%S').isoformat()
            except ValueError:
                pass
    if date:
        end = date.end()
    elif name:
        end = name.end()
    else:
        end = marker.end() - marker.start()
    result['signature_text'] = ' '.join(visible[:end].split())
    return result


def declared_date(value):
    if not value:
        return None
    match=re.fullmatch(r"D:(\d{14})(?:Z|[+-]\d{2}'?\d{2}'?)?",value.strip())
    if match:
        try:
            return datetime.strptime(match.group(1),"%Y%m%d%H%M%S").isoformat()
        except ValueError:
            pass
    return None


def inspect_pdf_signature(path, invoice_pages=None):
    result = {
        'signature_field_present': False,
        'signature_present': False,
        'signature_field_names': [],
        'signer_name': None,
        'signed_at': None,
        'signed_at_source': None,
        'declared_signing_times': [],
        'visible_signature_text': False,
        'signature_text': None,
        'pdf_signature_flags': None,
        'cryptographic_status': 'not_verified',
        'status': 'review_required',
        'warnings': [],
    }
    if Path(path).suffix.lower() != '.pdf':
        result['warnings'].append('Not a PDF; PDF signature inspection unavailable')
        return result
    with pymupdf.open(path) as doc:
        result['pdf_signature_flags'] = doc.get_sigflags()
        indices = invoice_pages or []
        for number in indices:
            if not isinstance(number, int) or number < 1 or number > doc.page_count:
                continue
            page = doc[number - 1]
            for widget in page.widgets() or []:
                if widget.field_type == pymupdf.PDF_WIDGET_TYPE_SIGNATURE:
                    result['signature_field_present'] = True
                    # An empty signature widget is not evidence of signing.
                    if getattr(widget, 'is_signed', False) is True:
                        result['signature_present'] = True
                    if getattr(widget, 'is_signed', False) is True:
                        try:
                            kind,value=doc.xref_get_key(widget.xref,"V/M")
                            if kind=="string":
                                result['declared_signing_times'].append(value)
                        except Exception:
                            pass
                    if widget.field_name not in result['signature_field_names']:
                        result['signature_field_names'].append(widget.field_name)
            evidence = visible_signature_details(page.get_text('text'))
            if evidence['visible_signature_text']:
                result['visible_signature_text'] = True
                result['visible_signature_source'] = 'native_pdf_text'
                result['visible_signature_page'] = number
                if evidence['signer_name']:
                    result['signer_name'] = evidence['signer_name']
                if evidence['signed_at']:
                    result['signed_at'] = evidence['signed_at']
                    result['signed_at_source'] = 'visible_signature_text'
                result['signature_text'] = evidence['signature_text']
    declared={date for value in result["declared_signing_times"] if (date:=declared_date(value))}
    if not result["signed_at"] and len(declared)==1:
        result["signed_at"]=next(iter(declared))
        result["signed_at_source"]="unverified_pdf_metadata"
    elif result["signed_at"] and declared and result["signed_at"] not in declared:
        result["warnings"].append("Visible signing time differs from PDF metadata")
    if result['signature_field_present']:
        result['warnings'].append('Signature field found, but signature contents, integrity and certificate trust have not been validated')
    else:
        result['warnings'].append('No PDF signature field found on selected invoice pages')
    return result


def merge_visible_ocr(signature, page_reads, min_score=0.80):
    """Use only selected invoice OCR passes as appearance evidence, never as a PDF signature."""
    if signature.get("visible_signature_text"):
        return signature
    for page_number, lines, method in page_reads:
        text = "\n".join(str(line.get("text", "")) for line in lines
                         if float(line.get("score", 0)) >= min_score)
        evidence = visible_signature_details(text)
        if evidence["visible_signature_text"]:
            for key, value in evidence.items():
                if value is not None and not signature.get(key):
                    signature[key] = value
            signature["visible_signature_text"] = True
            signature["visible_signature_source"] = method
            signature["visible_signature_page"] = page_number
            if evidence.get("signed_at") and not signature.get("signed_at_source"):
                signature["signed_at_source"] = "ocr_visible_signature_text"
            break
    return signature
