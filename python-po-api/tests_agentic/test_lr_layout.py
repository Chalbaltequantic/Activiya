import unittest
from agentic_validation.lr_layout import candidate, confirm_crop
from agentic_validation.fields import invoice_fields

def box(text,x,y,w,h,score=.98):
    return {"text":text,"score":score,"polygon":[[x,y],[x+w,y],[x+w,y+h],[x,y+h]]}

class LayoutTests(unittest.TestCase):
    def data(self):
        return [box("EXAMPLE TRANSPORT CO",400,40,800,50),
                box("N.No.:",70,180,150,45),
                box("9876543",310,175,220,60),
                box("F.M.No.:",650,200,120,35),
                box("Description (Said To Contain)",400,600,400,35),
                box("682",100,650,105,60)]

    def test_number_inside_label_region(self):
        self.assertEqual(candidate(self.data(),.90)["lr_number"],"9876543")

    def test_disallow_unlabelled_guess(self):
        self.assertIsNone(candidate([l for l in self.data() if l["text"]!="N.No.:"],.90)["lr_number"])

    def test_disallow_multiple_numbers(self):
        self.assertIsNone(candidate(self.data()+[box("7654321",435,180,80,40)],.90)["lr_number"])

    def test_crop_and_date(self):
        self.assertEqual(confirm_crop([box("9876543",0,0,200,40)],.90),"9876543")
        self.assertIsNone(confirm_crop([box("9876543",0,0,200,40,.8)],.90))
        self.assertEqual(invoice_fields("Tax Invoice\nBill No.: TEST-123\nDate :\n26-Sep-26")["invoice_date"],"2026-09-26")

if __name__=="__main__":
    unittest.main()
