"""Receipt abbreviations are accepted only with independent header evidence."""
import unittest
from unittest.mock import patch
import pymupdf
from PIL import Image
from agentic_validation import pipeline, spatial_extractor
from agentic_validation.lr_layout import candidate, abbreviated_crop_serial, abbreviated_serial_region


def line(text,x,y,w,h,score=.99):
    return {"text":text,"score":score,"polygon":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}


def form(serial="0012345", split=False, score=.99):
    lines=[line("CONSIGNMENT NOTE",142,112,140,12),
           line("CONSIGNOR COPY",380,78,150,18)]
    if split:
        lines += [line("CN",87,137,26,18),line(serial,126,137,80,18,score)]
    else:
        lines += [line("CN "+serial,87,137,120,18,score)]
    return lines+[line("Trip Id",87,176,70,18),line("Date 08/Dec/2026",87,213,172,18)]


class AbbreviatedReceiptTests(unittest.TestCase):
    def test_invoice_gr_table_and_receipt_cn_both_read(self):
        with pymupdf.open() as doc:
            page=doc.new_page(width=840,height=595)
            for x,y,text in ((40,40,"Tax Invoice"),(40,65,"Bill No: TEST-123"),
                             (40,100,"Sr"),(80,100,"Date"),(180,100,"Gr No."),
                             (300,100,"PO No"),(500,100,"Taxable Value"),
                             (40,120,"1"),(80,120,"08/12/26"),(180,120,"0012345"),
                             (300,120,"5000000001"),(500,120,"19638.00")):
                page.insert_text((x,y),text,fontsize=10)
            invoice=spatial_extractor.parse_native(page)["fields"]
        self.assertEqual(invoice.get("lr_number"),"0012345")
        role,first=pipeline.classify_scan(form())
        self.assertEqual(role,"lr")
        self.assertEqual(first["lr_number"],invoice["lr_number"])
        self.assertEqual(candidate(form(split=True),.90)["lr_number"],"0012345")

    def test_other_header_abbreviations(self):
        for title,tag in (("LORRY RECEIPT","L.R."),("GOODS RECEIPT","GR")):
            lines=[line(title,80,40,160,15),line(tag+" 0012345",75,65,130,18)]
            self.assertEqual(candidate(lines,.90)["lr_number"],"0012345")

    def test_reject_unanchored_credit_note_and_wrong_row(self):
        self.assertIsNone(candidate([line("CN 0012345",87,137,120,18)],.90)["lr_number"])
        self.assertIsNone(candidate([line("Tax Invoice",80,40,100,15)]+form(),.90)["lr_number"])
        lines=[line("CONSIGNMENT NOTE",142,112,140,12),line("CN",87,137,26,18),
               line("0012345",126,213,80,18)]
        self.assertIsNone(candidate(lines,.90)["lr_number"])

    def test_conflicting_serials_not_accepted(self):
        read=candidate(form()+[line("LR No: 7654321",250,300,140,18)],.90)
        self.assertIsNone(read["lr_number"])
        self.assertTrue(read["method"].startswith("ambiguous"))
        reads=[line("CN 0012345",5,5,120,18),line("7654321",5,35,100,18)]
        self.assertIsNone(abbreviated_crop_serial(reads,.90,"CN"))

    def test_low_confidence_not_standalone(self):
        low=form(score=.82)
        self.assertIsNone(candidate(low,.90)["lr_number"])
        self.assertIsNotNone(abbreviated_serial_region(low,.90))
        strong=candidate(form(),.90)
        a,b=pipeline.corroborate_lr(strong,candidate(low,.90),form(),low)
        self.assertEqual(a["lr_number"],b["lr_number"])

    def test_two_full_page_passes(self):
        image=Image.new("RGB",(840,595),"white")
        detail={"page":2,"ocr_lines":form()}
        with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",return_value=form(split=True)):
            result=pipeline.lr_data(None,image,candidate(form(),.90),detail,[])
        self.assertEqual(result["lr_number"],"0012345")
        self.assertEqual(result["serial_number_evidence"]["status"],"ocr_consensus")

    def test_faint_header_two_crops_and_mismatch(self):
        image=Image.new("RGB",(840,595),"white")
        faint=form(serial="")  # OCR saw the CN label but no number.
        first=candidate(faint,.90)
        self.assertIsNone(first["lr_number"])
        crop=[line("CN 0012345",10,10,130,18)]
        for final,expected in ((crop,"0012345"),([line("CN 7654321",10,10,130,18)],None)):
            detail={"page":2,"ocr_lines":faint}
            with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",side_effect=[faint,crop,final]):
                result=pipeline.lr_data(None,image,first,detail,[])
            self.assertEqual(result["lr_number"],expected)

    def test_header_crop_retry_when_one_full_page_failed(self):
        image=Image.new("RGB",(840,595),"white")
        valid=form()
        faint=form(serial="")
        detail={"page":2,"ocr_lines":valid}
        crop=[line("CN 0012345",5,5,120,18)]
        with patch.object(pipeline,"render",return_value=image), patch.object(pipeline,"timed_ocr",side_effect=[faint,crop]):
            result=pipeline.lr_data(None,image,candidate(valid,.90),detail,[])
        self.assertEqual(result["lr_number"],"0012345")
        self.assertEqual(result["serial_number_evidence"]["retry_method"],"labelled_alias_crop_consensus")
