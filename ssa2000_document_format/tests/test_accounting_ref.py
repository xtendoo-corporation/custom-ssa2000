from odoo.tests import Form, tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestAccountingRef(TransactionCase):
    def test_accounting_ref_on_vendor_bill(self):
        partner = self.env["res.partner"].create({"name": "Proveedor ITV"})
        form = Form(self.env["account.move"].with_context(default_move_type="in_invoice"))
        form.partner_id = partner
        form.invoice_date = "2026-12-10"
        form.ssa_accounting_ref = "5290"
        with form.invoice_line_ids.new() as line:
            line.name = "ITV"
            line.quantity = 1
            line.price_unit = 33.06
        bill = form.save()
        self.assertEqual(bill.ssa_accounting_ref, "5290")
        found = self.env["account.move"].search([("ssa_accounting_ref", "=", "5290")])
        self.assertIn(bill, found)
        # no se copia al duplicar: cada factura archiva su propio número
        self.assertFalse(bill.copy().ssa_accounting_ref)
