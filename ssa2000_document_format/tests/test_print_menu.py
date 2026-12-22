from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestPrintMenu(TransactionCase):
    def _names(self, move_type):
        partner = self.env["res.partner"].create({"name": "Menu test"})
        move = self.env["account.move"].create(
            {
                "move_type": move_type,
                "partner_id": partner.id,
                "invoice_date": "2026-12-10",
                "invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": 1.0, "tax_ids": False})],
            }
        )
        bound = self.env["ir.actions.actions"].get_bindings("account.move").get("report", [])
        ids = [r["id"] for r in bound]
        valid = self.env["ir.actions.report"].browse(ids).get_valid_action_reports("account.move", move.ids)
        return [r["name"] for r in bound if r["id"] in valid]

    def test_self_billing_only_in_purchases(self):
        for mt in ("out_invoice", "out_refund"):
            self.assertNotIn("Autofactura", self._names(mt), mt)
        for mt in ("in_invoice", "in_refund"):
            self.assertIn("Autofactura", self._names(mt), mt)
