import unittest
from agentic_validation import fields, pipeline, spatial_extractor as spatial


def line(text, y):
    return {"text": text, "score": .99,
            "polygon": [[20, y], [20 + len(text)*8, y], [20 + len(text)*8, y+15], [20, y+15]]}


class RoutingTests(unittest.TestCase):
    def route(self, text):
        return spatial.classify_aliases(text, fields.classify(text))

    def test_service_invoice_with_transport_references(self):
        text = "SERVICE INVOICE NO\nINV-1234\nInvoice Dated\n19-Nov-26\nGSTN\nSAC\nConsignee\nLR No"
        self.assertEqual(fields.classify(text), "lr")
        self.assertEqual(self.route(text), "invoice")

    def test_real_lr_with_cn_date(self):
        lines = [line(t, 20*i) for i,t in enumerate(
            ["C.N. No: 1234567", "C.N. Date: 19-Nov-26", "Driver", "POD", "Description", "Pkgs", "Way Bill No: 123456789012"])]
        role, candidate = pipeline.classify_scan(lines)
        self.assertEqual(role, "lr")
        self.assertEqual(candidate.get("lr_number"), "1234567")

    def test_route_from_to_not_email(self):
        text = "From: Delhi\nTo: Mumbai\nC.N. No: 1234567\nConsignor\nConsignee\nTruck No\nDelivery\nPackages"
        self.assertEqual(fields.classify(text), "confirmation_email")
        self.assertEqual(self.route(text), "lr")

    def test_really_email_with_lr_references(self):
        text = "From: dispatch@example.invalid\nTo: admin@example.invalid\nC.N. No: 1234567\nConsignor\nConsignee\nTruck No\nDelivery\nPackages"
        self.assertEqual(self.route(text), "confirmation_email")

    def test_actual_subject_header(self):
        text = "From: Dispatch\nTo: Accounts\nSubject: freight approval\nC.N. No: 1234567\nConsignor\nConsignee\nTruck No\nDelivery\nPackages"
        self.assertEqual(self.route(text), "confirmation_email")

    def test_no_lr_from_waybill_only(self):
        text = "Way Bill No: 123456789012\nC.N. Date: 19-Nov-26\nDriver\nPOD\nDescription"
        self.assertEqual(self.route(text), "unknown")

    def test_waybill_does_not_conflict_with_invoice_number(self):
        data = fields.invoice_fields("Tax Invoice\nInvoice No: INV-100\nE-Way Bill No: 123456789012")
        self.assertEqual(data["invoice_number"], "INV-100")
        self.assertNotIn("invoice_number", data["conflicting_fields"])

    def test_invoice_annexure_not_lr_without_form_evidence(self):
        text = "Invoice No: INV-100\nLR/CN No: 1234567\nLR/CN Date: 19-Nov-26\nFreight\nDestination"
        self.assertNotEqual(self.route(text), "lr")

    def test_true_lr_not_service_invoice(self):
        text = "Lorry Receipt\nService Invoice No\nInvoice Dated\nGSTN\nSAC\nConsignor\nC.N. No."
        self.assertEqual(self.route(text), "lr")
