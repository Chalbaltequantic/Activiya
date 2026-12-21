import unittest
from PIL import Image, ImageDraw
from agentic_validation import fields, scanned_table as table
from agentic_validation.lr_layout import candidate, handwriting_region, handwriting_variants, handwriting_serial


def line(text, box, score=.99):
    x,y,a,b=box
    return {"text":text,"score":score,"polygon":[[x,y],[a,y],[a,b],[x,b]]}


class RecoveryTests(unittest.TestCase):
    def test_docket_receipt_routing(self):
        lines=[line("Consignment Note",(100,2,300,22)),
               line("Docket No.",(10,30,100,50)),
               line("0001234",(95,30,200,50)),
               line("Driver Copy",(310,30,400,50)),
               line("Consignee",(10,60,100,80)),
               line("Freight Details",(110,60,240,80)),
               line("From: A",(10,90,90,110)),
               line("To: B",(110,90,200,110))]
        text="\n".join(l["text"] for l in lines)
        self.assertEqual(fields.classify(text),"lr")
        self.assertEqual(candidate(lines,.90)["lr_number"],"0001234")
        self.assertEqual(fields.classify(text+"\nSubject: Shipment"),"confirmation_email")
        self.assertEqual(fields.classify(text.replace("From: A","From: abc@example.com")),"confirmation_email")

    def make_table(self):
        im=Image.new("RGB",(850,230),"white")
        draw=ImageDraw.Draw(im)
        for x in (10,130,250,390,520,630,770):
            draw.line((x,20,x,110),fill="black",width=2)
        for y in (20,60,82,110):
            draw.line((10,y,770,y),fill="black",width=2)
        lines=[line("LR No",(30,38,105,58)),line("LR Date",(145,38,230,58)),
               line("PO No",(270,38,360,58)),line("Freight",(410,38,500,58)),
               line("Sub Total",(660,38,750,58)),
               line("0001234 19/11/26 5000001234 1000 20 1020",(22,64,765,80)),
               line("Total: 1020.00",(630,88,755,108))]
        return im,lines

    def test_grid(self):
        im,lines=self.make_table()
        plan=table.plan_crops(im,lines,lines,.9)
        self.assertIsNotNone(plan)
        self.assertEqual(len(plan["boxes"]),6)
        self.assertIn("charge_4",plan["boxes"])
        self.assertIsNone(table.merged_layout(lines[:-1],.9))
        self.assertIsNone(table.plan_crops(im,lines,lines[:-1],.9))
        self.assertIsNone(table.plan_crops(Image.new("RGB",im.size,"white"),lines,lines,.9))

    def test_board_agreement(self):
        boxes={"lr_number":[0,0,100,20],"lr_date":[0,0,100,20],
               "po_number":[0,0,100,20],"freight":[0,0,100,20],
               "subtotal":[0,0,100,20],"charge_4":[0,0,100,20]}
        board,slots=table.crop_board(Image.new("RGB",(100,20),"white"),boxes)
        values=["0001234","19-Nov-26","5000001234","1,000.00","1020","20"]
        lines=[line(v,(40,slot[1]+10,150,slot[1]+40)) for slot,v in zip(slots.values(),values)]
        one=table.read_board(lines,slots,.9)
        self.assertEqual(one["lr_date"],"2026-11-19")
        self.assertEqual(one["lr_number"],"0001234")
        self.assertEqual(table.reconcile(one,one,boxes,"1020.00","1020.00")["amount"],"1020.00")
        two={**one,"lr_number":"0001235","charge_4":"30.00"}
        self.assertNotIn("lr_number",table.reconcile(one,two,boxes,"1020.00","1020.00"))
        self.assertNotIn("amount",table.reconcile(one,two,boxes,"1020.00","1020.00"))
        lines.append(line("123",(40,45,150,55),.60))
        self.assertNotIn("lr_number",table.read_board(lines,slots,.9))

    def test_tax_summary(self):
        lines=[line("Reverse Charge Yes",(10,10,200,30)),
               line("Total: 1020",(10,40,200,60)),
               line("CGST: 0",(10,70,100,90)),
               line("SGST: 0",(10,100,100,120)),
               line("IGST:",(10,130,100,150)),
               line("0",(110,130,160,150)),
               line("Net Payable Amount: 1020",(10,160,200,180))]
        self.assertEqual(table.charge_summary(lines,.9),"1020.00")
        bad=list(lines); bad[5]=line("20",(110,130,160,150))
        self.assertIsNone(table.charge_summary(bad,.9))
        self.assertIsNone(table.charge_summary(lines[1:],.9))

    def test_faint_serial(self):
        lines=[line("No. 22",(45,83,90,110),.79),line("Date",(50,125,105,140))]
        region=handwriting_region(lines,[20,75,240,145])
        self.assertLess(region[3],125)
        first,second=handwriting_variants(Image.new("RGB",(220,70),(230,210,160)))
        self.assertEqual(first.mode,"RGB")
        self.assertEqual(second.size,first.size)
        good=[line("0001234",(5,5,100,25))]
        self.assertEqual(handwriting_serial(good,.9),"0001234")
        self.assertIsNone(handwriting_serial(good+[line("22",(5,30,100,50),.60)],.9))
        self.assertIsNone(handwriting_serial(good+[line("12345",(5,30,100,50),.96)],.9))
