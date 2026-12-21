import unittest
import pymupdf
from agentic_validation import spatial_extractor as s

def line(text,x,y,w=None,score=.99,h=16):
    w=w or max(20,len(text)*7)
    return {"text":text,"score":score,"polygon":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}

class ContextualDateTests(unittest.TestCase):
    def test_image_layout_native_pdf(self):
        with pymupdf.open() as doc:
            page=doc.new_page(width=650,height=500)
            for x,y,text in [(40,40,"Invoice No."),(350,40,"Dated"),
                             (40,57,"FRT/26-27/321"),(350,57,"19-Nov-26"),
                             (40,80,"Delivery Note"),(350,80,"Mode/Terms of Payment"),
                             (40,125,"Reference No. & Date."),(350,125,"Other References"),
                             (350,142,"Oct-2026"),(40,170,"Buyer’s Order No."),
                             (350,170,"Dated"),(350,187,"20-Oct-26"),
                             (40,220,"Dispatch Doc No."),(350,220,"Delivery Note Date"),
                             (350,237,"18-Nov-26")]:
                page.insert_text((x,y),text,fontsize=12)
            result=s.parse_native(page)
            self.assertEqual(result["fields"].get("invoice_number"),"FRT/26-27/321")
            self.assertEqual(result["fields"].get("invoice_date"),"2026-11-19")
            self.assertNotIn("invoice_date",result["conflicting_fields"])

    def test_scanned_header_two_dates(self):
        raw=[line("Invoice No.",30,40),line("Dated",340,40),
             line("FRT/26-27/321",30,60),line("19-Nov-26",340,60),
             line("Buyer’s Order No.",30,100),line("Dated",340,100),
             line("20-Oct-26",340,120)]
        result=s.parse_ocr(raw,.9)
        self.assertEqual(result["fields"].get("invoice_date"),"2026-11-19")

    def test_inline_paired_date(self):
        raw=[line("Invoice No: FRT/26-27/321",30,40),line("Dated: 19-Nov-26",340,40)]
        self.assertEqual(s.parse_ocr(raw,.9)["fields"].get("invoice_date"),"2026-11-19")

    def test_unpaired_order_date(self):
        raw=[line("Buyer’s Order No.",30,40),line("Dated",340,40),
             line("5000000231",30,60),line("20-Oct-26",340,60)]
        self.assertIsNone(s.parse_ocr(raw,.9)["fields"].get("invoice_date"))

    def test_conflicting_explicit_date(self):
        raw=[line("Invoice No.",30,40),line("Dated",340,40),
             line("FRT/26-27/321",30,60),line("19-Nov-26",340,60),
             line("Invoice Date: 20-Nov-26",30,100)]
        result=s.parse_ocr(raw,.9)
        self.assertIsNone(result["fields"].get("invoice_date"))
        self.assertIn("invoice_date",result["conflicting_fields"])

    def test_date_formats(self):
        for raw in ("19-Nov-26","19-Nov-2026","19/11/2026","19.11.26","2026-11-19","19 November 2026"):
            self.assertEqual(s.parse_date(raw),"2026-11-19")
        self.assertIsNone(s.parse_date("Oct-2026"))

if __name__=="__main__":
    unittest.main()
