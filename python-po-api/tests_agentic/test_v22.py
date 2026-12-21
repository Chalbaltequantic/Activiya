import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw
from agentic_validation import pipeline, fields
from agentic_validation.scan_invoice import scan_invoice_fields
from agentic_validation.lr_layout import candidate
from agentic_validation.signature_checker import visible_signature_details, declared_date
from agentic_validation.local_evidence import colored_ink_regions as colored_regions
from agentic_validation.stamp_rank import ranked_regions
from agentic_validation.assessment import FreightExpected, assess_fields
import test_dynamic_pages; from test_dynamic_pages import INVOICE, LR, lines


def box(text, x, y, width=110, height=25, score=.98):
    return {"text":text,"score":score,"polygon":[[x,y],[x+width,y],[x+width,y+height],[x,y+height]]}


class UniversalV22Tests(unittest.TestCase):
    def invoice(self):
        return [
            box("Tax Invoice", 0, 10),
            box("Bill No.", 50, 70), box(":", 165, 70, 5), box("AB12345", 50, 100),
            box("PO No.: 5000012345", 300, 70, 210),
            box("Date", 600, 70, 60), box(":", 660, 70, 5), box("15-12-2026", 600, 100),
            box("Sr.", 0, 180, 50), box("Date", 100, 180, 70), box("LR No.", 275, 180, 80),
            box("Vehicle", 440, 180), box("Freight", 640, 180),
            box("1", 10, 220, 10), box("30-11-2026 AB60128", 100, 220, 260),
            box("TRUCK1", 450, 220), box("12345.00", 650, 220),
            box("Total: 12345.00", 590, 300, 190), box("GST payable under RCM", 60, 350, 300),
        ]

    def test_geometry_rcm(self):
        result = scan_invoice_fields(self.invoice(), .90)
        for key, value in {"invoice_number":"AB12345","po_number":"5000012345",
                           "invoice_date":"2026-12-15","lr_number":"AB60128",
                           "lr_date":"2026-11-30","amount":"12345.00",
                           "gross_amount":"12345.00","amount_basis":"rcm_freight_column_and_total"}.items():
            self.assertEqual(result[key],value,key)

    def test_gross_not_taxable_when_rcm_not_confirmed(self):
        result=scan_invoice_fields(self.invoice()[:-1],.90)
        self.assertIsNone(result["amount"])

    def test_conflicting_po(self):
        result=scan_invoice_fields(self.invoice()+[box("PO No.: 5000099999",300,130,210)],.90)
        self.assertIsNone(result["po_number"])

    def test_prefixed_lr(self):
        scan=[box("Lorry Receipt",10,10),box("Sr. No.: AB",10,70),box("60128",65,100),
              box("Consignor",10,180),box("CN No.: 60128",300,180)]
        self.assertEqual(candidate(scan,.90)["lr_number"],"AB60128")
        self.assertIsNone(candidate(scan+[box("LR No.: XY60128",300,210)],.90)["lr_number"])
        self.assertIsNone(candidate(scan[:1]+scan[2:4],.90)["lr_number"])

    def test_day_first_signature_text(self):
        evidence=visible_signature_details("Digitally signed by Test Person\nDate & Time: 15-12-2026 17:50:54 IST")
        self.assertEqual(evidence["signed_at"],"2026-12-15T17:50:54")
        self.assertEqual(evidence["signer_name"],"Test Person")
        self.assertEqual(declared_date("D:20261215175054+05'30'"),"2026-12-15T17:50:54")

    def test_four_page_cap(self):
        fixture=test_dynamic_pages.DynamicPagesTests()
        fixture.setUp()
        try:
            with patch.object(pipeline.config,"MAX_PROCESS_PAGES",4):
                result=fixture.extract([INVOICE,[],[],[],[]],{2:[],3:[],4:[]})
            self.assertEqual(result["page_count"],5)
            self.assertEqual(result["processed_pages"],[1,2,3,4])
            self.assertEqual(result["skipped_pages"],[5])
            self.assertFalse(result["lr_number_match"]["exact_match"])
            self.assertEqual(len(result["page_details"]["combined_file"]),4)
        finally:
            fixture.doCleanups()

    def test_delivery_exception_blocks_valid_field_result(self):
        data={"success":True,"invoice":{"invoice_number":"INV1","po_number":"PO1","lr_number":"ABC123",
            "amount":"100","amount_basis":"taxable_value","gross_amount":"118","tax_evidence":{"values":{"igst_amount":"18.00"},"conflicts":[]},"gstins_found":["07AAAAA0000A1Z0","09BBBBB0000B1Z0"]},"lr":{"lr_number":"ABC123",
            "delivery_exception_candidates":pipeline.delivery_exception_candidates([box("1BOX SHORT",10,10,score=.75)])},
            "invoice_digital_signature":{"signature_present":True},"lr_number_match":{"exact_match":True}}
        expected=FreightExpected(invoice_number="INV1",po_number="PO1",lr_number="ABC123",freight_amount="100.00")
        self.assertEqual(assess_fields(data,expected)["status"],"review_required")

    def test_round_stamp_candidate(self):
        image=Image.new("RGB",(600,800),"white")
        draw=ImageDraw.Draw(image)
        draw.ellipse((200,440,340,580),outline=(120,30,150),width=5)
        draw.line((175,535,375,505),fill=(20,40,200),width=4)
        regions=colored_regions(image)
        picks=ranked_regions(image,[],regions,colored_regions)
        self.assertTrue(any(p["kind"]=="circular_ink_candidate" for p in picks))

    def test_rectangular_company_stamp_candidate(self):
        image=Image.new("RGB",(600,800),"white")
        draw=ImageDraw.Draw(image)
        draw.text((210,490),"EXAMPLE PRIVATE LIMITED",fill=(30,60,170))
        draw.text((210,525),"PLOT 123 ROAD",fill=(30,60,170))
        data=[box("EXAMPLE PRIVATE LIMITED",210,489,145,15),box("PLOT 123 ROAD",210,525,80,15)]
        picks=ranked_regions(image,data,colored_regions(image),colored_regions)
        self.assertTrue(any(p["kind"]=="colored_company_address_candidate" for p in picks))
