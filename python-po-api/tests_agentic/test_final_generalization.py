import unittest
from PIL import Image
from agentic_validation import fields, native_rcm as r, orientation, pipeline
from agentic_validation.lr_layout import candidate, title_serial_region, title_crop_serial
from agentic_validation.spatial_extractor import is_lr_reverse


def line(text, box, score=.99):
    x,y,a,b=box
    return {"text":text,"score":score,"polygon":[[x,y],[a,y],[a,b],[x,b]]}


class FinalGeneralizationTests(unittest.TestCase):
    def test_single_rcm_row_missing_po(self):
        tables=[
            [["Source","Destination","LR/CN No.","LR/CN Date","Amount","Freight Type (RC/Adhoc)","PO No."],
             ["A","B","0001234","19-Nov-26","1,500.00","ADHOC","-"]],
            [["Rupees in word","One thousand five hundred","Total: 1500.00"]]
        ]
        item=r.reconcile_single_amount(tables,"0001234")
        self.assertEqual(item["amount"],"1500.00")
        self.assertEqual(item["po_status"],"not_printed")
        self.assertEqual(item["freight_type"],"ADHOC")
        self.assertTrue(r.is_rcm("GST Will Be Paid By Consignor/Consignee"))
        self.assertIsNone(r.reconcile_single_amount(tables,"1234"))
        tables[1][0][2]="Total: 1501.00"
        self.assertIsNone(r.reconcile_single_amount(tables,"0001234"))
        tables[1][0][2]="Total: 1500.00\nIGST: 20.00"
        self.assertIsNone(r.reconcile_single_amount(tables,"0001234"))

    def test_legal_reverse_untitled(self):
        text="\n".join([
            "Where a bank has agreed to accept the goods under carriage",
            "Consignor shall be primarily liable for carriage under this agreement",
            "The right of recourse against the transport operator will remain unchanged",
            "The transport operator shall have the right to entrust the goods",
            "The consignor is responsible for all consequences of improper packaging",
            "Any circumstance surrounding the issue of the lorry receipt must be recorded",
        ])
        self.assertTrue(is_lr_reverse(text,{}))
        self.assertFalse(is_lr_reverse(text,{"lr_number":"1234567"}))
        self.assertFalse(is_lr_reverse("Consignment note\nConsignor shall be primarily liable",{}))

    def test_route_from_to_is_not_email(self):
        form="Consignor: A\nConsignee: B\nG.R. No.: 1234567\nDate: 19/11/26\nFrom: DELHI\nTo: PUNE\nDescription: Boxes"
        self.assertEqual(fields.classify(form),"lr")
        self.assertEqual(fields.classify(form+"\nSubject: Shipment"),"confirmation_email")
        self.assertEqual(fields.classify(form.replace("From: DELHI","From: test@example.com")),"confirmation_email")

    def test_title_serial_geometry(self):
        lines=[line("Consignment Note",(20,20,200,44)),line("1234567",(40,48,150,75)),
               line("Consignor",(20,90,100,115)),line("Consignee",(20,120,100,145))]
        self.assertEqual(candidate(lines,.90)["lr_number"],"1234567")
        self.assertIsNone(candidate(lines[:2],.9)["lr_number"])
        # Two different possible identifiers are not resolved by expected data.
        lines.append(line("7654321",(40,48,150,75)))
        self.assertIsNone(candidate(lines,.9)["lr_number"])

    def test_explicit_overlapping_label(self):
        lines=[line("SERIAL NO.",(17,20,100,45)),line("0001234",(85,19,160,46)),
               line("Consignment Note",(200,80,350,100))]
        self.assertEqual(candidate(lines,.9)["lr_number"],"0001234")

    def test_two_pass_moderate_label(self):
        initial=[line("CN No.: 1234567",(10,10,200,30),.98)]
        retry=[line("CN No.: 1234567",(10,10,200,30),.89)]
        a,b=pipeline.corroborate_lr(candidate(initial,.9),candidate(retry,.9),initial,retry)
        self.assertEqual(a["lr_number"],b["lr_number"])
        a,b=pipeline.corroborate_lr(candidate(initial,.9),{},initial,
                                     [line("CN No.: 7654321",(10,10,200,30),.89)])
        self.assertIsNone(b.get("lr_number"))

    def test_receipt_serial_region(self):
        lines=[line("Consignment Note",(40,40,240,65)),
               line("No. 22",(45,83,90,110),.79),
               line("Consignor",(40,140,200,160)),
               line("Consignee",(40,170,200,190))]
        self.assertIsNotNone(title_serial_region(lines,.9))
        self.assertIsNone(title_serial_region(lines[:2],.9))
        self.assertEqual(title_crop_serial([line("No. 0001234",(5,5,100,25))],.9),"0001234")
        self.assertIsNone(title_crop_serial([line("No. 0001234",(5,5,100,25)),
            line("98765",(5,30,100,50))],.9))
        self.assertIsNone(title_crop_serial([line("No. 22?",(5,5,100,25))],.9))

    def test_rotation_is_bounded_and_coordinate_mapping(self):
        image=Image.new("RGB",(200,100))
        sideways=[line("garbled",(i*10,1,i*10+5,90),.8) for i in range(10)]
        upright=[line("Consignment note",(1,i*15,90,i*15+8)) for i in range(10)]
        calls=[]
        def read(img, phase):
            calls.append(phase)
            return upright
        out, reads, degrees=orientation.recover(image,sideways,lambda lines:("lr",{}),read)
        self.assertEqual(degrees,90)
        self.assertEqual(out.size,(100,200))
        self.assertEqual(len(calls),1)
        self.assertEqual(orientation.original_coordinates([line("x",(10,20,50,30))],image,90)[0]["polygon"][0],[20,90])
        self.assertEqual(orientation.recover(image,upright,lambda lines:("lr",{}),read)[2],0)
        self.assertEqual(len(calls),1)


if __name__=="__main__":
    unittest.main()
