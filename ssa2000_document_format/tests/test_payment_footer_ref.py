from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestPaymentFooterRef(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Cliente pagos test"})
        cls.bank_j = cls.env["account.journal"].create(
            {"name": "Transferencia test", "type": "bank", "code": "TRFT"}
        )
        cls.cash_j = cls.env["account.journal"].create({"name": "Caja test", "type": "cash", "code": "CAJT"})
        cls.pag_j = cls.env["account.journal"].create({"name": "Pagarés test", "type": "bank", "code": "PAGT"})

    def _invoice(self, move_type="out_invoice", **kw):
        vals = {
            "move_type": move_type,
            "partner_id": self.partner.id,
            "invoice_date": "2026-12-10",
            "invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": 100.0, "tax_ids": False})],
            **kw,
        }
        return self.env["account.move"].create(vals)

    def _pay(self, invoice, journal, **wizard_vals):
        ctx = {"active_model": "account.move", "active_ids": invoice.ids}
        wiz = self.env["account.payment.register"].with_context(**ctx).create(
            {"journal_id": journal.id, "payment_date": "2026-12-15", **wizard_vals}
        )
        return wiz._create_payments()

    def _footer(self, invoice):
        return invoice._ssa_payment_text()

    # (a) Nº de pagaré
    def test_promissory_number_wizard_to_payment_not_memo(self):
        inv = self._invoice()
        inv.action_post()
        payment = self._pay(
            inv, self.pag_j, promissory_note=True, date_due="2026-12-20", ssa_promissory_number="27.001"
        )
        self.assertEqual(payment.ssa_promissory_number, "27.001")
        self.assertTrue(payment.promissory_note)
        self.assertNotIn("27.001", payment.memo or "")

    def test_promissory_number_ignored_when_not_promissory(self):
        inv = self._invoice()
        inv.action_post()
        payment = self._pay(inv, self.bank_j, ssa_promissory_number="999")
        self.assertFalse(payment.ssa_promissory_number)

    # (b) pie de factura de venta
    def test_footer_without_payment_keeps_fixed_text(self):
        inv = self._invoice()
        inv.action_post()
        self.assertEqual(self._footer(inv), "")
        html = self.env["ir.actions.report"]._render_qweb_html(
            "account.report_invoice_with_payments", inv.ids
        )[0].decode()
        self.assertNotIn("Pagada el", html)

    def test_footer_promissory(self):
        inv = self._invoice()
        inv.action_post()
        self._pay(inv, self.pag_j, promissory_note=True, date_due="2026-12-20", ssa_promissory_number="27.001")
        text = self._footer(inv)
        self.assertIn("Pagaré", text)
        self.assertIn("nº 27.001", text)
        self.assertIn("vencimiento 20/12/2026", text)

    def test_footer_transfer_and_cash_with_payment_date(self):
        inv = self._invoice()
        inv.action_post()
        self._pay(inv, self.bank_j)
        text = self._footer(inv)
        self.assertIn("Transferencia", text)
        self.assertIn("Pagada el 15/12/2026", text)
        inv2 = self._invoice()
        inv2.action_post()
        self._pay(inv2, self.cash_j)
        self.assertIn("Efectivo", self._footer(inv2))

    def test_footer_shows_method_not_bank_name(self):
        """Un diario llamado «Santander» no debe salir como forma de pago: es el banco, no el método."""
        santander = self.env["account.journal"].create({"name": "Santander", "type": "bank", "code": "STDT"})
        visa = self.env["account.journal"].create({"name": "Visa Santander", "type": "bank", "code": "VSNT"})
        talon = self.env["account.journal"].create({"name": "Talones", "type": "cash", "code": "TALT"})
        for journal, expected in ((santander, "Transferencia"), (visa, "Tarjeta Visa"), (talon, "Talón")):
            inv = self._invoice()
            inv.action_post()
            self._pay(inv, journal)
            text = self._footer(inv)
            self.assertIn(expected, text)
            self.assertNotIn("Santander", text)

    def test_footer_rendered_in_invoice_pdf(self):
        inv = self._invoice()
        inv.action_post()
        self._pay(inv, self.cash_j)
        html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", inv.ids)[0].decode()
        self.assertIn("Efectivo", html)

    # (c) Nº de factura del proveedor
    def test_vendor_ref_required_on_post(self):
        bill = self._invoice("in_invoice")
        with self.assertRaises(UserError):
            bill.action_post()
        bill.ref = "F-123"
        bill.action_post()
        self.assertEqual(bill.state, "posted")

    def test_vendor_ref_not_required_for_self_billing(self):
        fp = self.env["account.fiscal.position"].create({"name": "REAGP prueba"})
        bill = self._invoice("in_invoice", fiscal_position_id=fp.id)
        self.assertTrue(bill.ssa_is_self_billing)
        bill.action_post()
        self.assertEqual(bill.state, "posted")

    def test_vendor_ref_field_label_and_required_in_form(self):
        arch = self.env["account.move"].with_context(default_move_type="in_invoice").get_view(
            view_id=self.env.ref("account.view_move_form").id
        )["arch"]
        self.assertIn("Nº de factura del proveedor", arch)
        self.assertIn("not ssa_is_self_billing", arch)

    def test_self_billing_report_prints_ref_and_payment(self):
        bill = self._invoice("in_invoice", ref="21ftd833")
        bill.action_post()
        self._pay(bill, self.cash_j)
        html = self.env["ir.actions.report"]._render_qweb_html(
            "ssa2000_document_format.report_self_billing_document", bill.ids
        )[0].decode()
        self.assertIn("Nº de factura del proveedor", html)
        self.assertIn("21ftd833", html)
        self.assertIn("Efectivo", html)
        self.assertIn("Pagada el", html)

    def test_standard_purchase_invoice_prints_ref_and_payment(self):
        bill = self._invoice("in_invoice", ref="21ftd833")
        bill.action_post()
        self._pay(bill, self.cash_j)
        html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", bill.ids)[0].decode()
        self.assertIn("Nº de factura del proveedor", html)
        self.assertIn("21ftd833", html)
        self.assertIn("Efectivo", html)
        self.assertIn("Pagada el", html)
        # La factura normal conserva su cabecera; la Autofactura no
        self.assertIn("company_address", html)
        auto = self.env["ir.actions.report"]._render_qweb_html(
            "ssa2000_document_format.report_self_billing_document", bill.ids
        )[0].decode()
        self.assertNotIn("company_address", auto)

    def test_standard_purchase_invoice_without_ref_or_payment(self):
        bill = self._invoice("in_invoice", ref="X-1")
        bill.action_post()
        html = self.env["ir.actions.report"]._render_qweb_html("account.report_invoice", bill.ids)[0].decode()
        self.assertNotIn("Forma de pago", html)
