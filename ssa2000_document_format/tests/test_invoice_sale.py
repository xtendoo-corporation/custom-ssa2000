from odoo import Command, fields
from odoo.tests import tagged
from odoo.tools import is_html_empty
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestInvoiceSale(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.invoice = cls.init_invoice("out_invoice", products=cls.product_a, post=True)

    def _reverse(self, reason):
        wizard = (
            self.env["account.move.reversal"]
            .with_context(active_model="account.move", active_ids=self.invoice.ids)
            .create({"reason": reason, "journal_id": self.invoice.journal_id.id})
        )
        return self.env["account.move"].browse(wizard.refund_moves()["res_id"])

    def _render(self, move):
        """Cuerpo de la factura sin layout externo (evita cargar los assets del PDF)."""
        return str(
            self.env["ir.qweb"]._render(
                "account.report_invoice_document", {"o": move, "docs": move, "lang": "es_ES", "company": move.company_id,
                 "is_html_empty": is_html_empty}
            )
        )

    def test_refund_reason_free_text(self):
        reason = "Mercancía devuelta, calibre no conforme: ñ & <b>"
        refund = self._reverse(reason)
        self.assertEqual(refund.ssa_refund_reason, reason)
        self.assertEqual(refund._ssa_refund_reason(), reason)
        refund.ssa_refund_reason = "Otro texto libre"
        self.assertEqual(refund._ssa_refund_reason(), "Otro texto libre")

    def test_refund_without_reason(self):
        refund = self._reverse(False)
        self.assertFalse(refund._ssa_refund_reason())

    def test_refund_reason_in_pdf(self):
        refund = self._reverse("Motivo de prueba 123")
        refund.action_post()
        html = self._render(refund)
        self.assertIn("Motivo de prueba 123", html)

    def test_pdf_labels_albaran_and_lote(self):
        self.invoice.button_draft()
        self.invoice.invoice_origin = "ALB/00001"
        self.invoice.ref = "REF-CLIENTE"
        self.invoice.action_post()
        html = self._render(self.invoice)
        self.assertIn("Nº Albarán", html)
        self.assertIn("ALB/00001", html)
        self.assertNotIn("REF-CLIENTE", html)

    def test_payment_buttons_views(self):
        form = self.env["account.move"].get_view(self.env.ref("account.view_move_form").id)["arch"]
        self.assertIn('string="Cobrar"', form)
        wiz = self.env["account.payment.register"].get_view(
            self.env.ref("account.view_account_payment_register_form").id
        )["arch"]
        self.assertIn('string="Crear cobro"', wiz)
