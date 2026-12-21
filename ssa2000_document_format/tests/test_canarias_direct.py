from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import tagged
from odoo.tools import is_html_empty
from odoo.addons.account.tests.common import AccountTestInvoicingCommon


@tagged("post_install", "-at_install")
class TestCanariasDirect(AccountTestInvoicingCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        spain = cls.env.ref("base.es")
        cls.state_gc = cls.env["res.country.state"].search([("code", "=", "GC"), ("country_id", "=", spain.id)], limit=1)
        cls.state_se = cls.env["res.country.state"].search([("code", "=", "SE"), ("country_id", "=", spain.id)], limit=1)
        cls.partner_canarias = cls.env["res.partner"].create(
            {"name": "Cliente Las Palmas", "country_id": spain.id, "state_id": cls.state_gc.id, "zip": "35001"}
        )
        cls.partner_peninsula = cls.env["res.partner"].create(
            {"name": "Cliente Sevilla", "country_id": spain.id, "state_id": cls.state_se.id, "zip": "41001"}
        )
        cls.env["res.lang"]._activate_lang("es_ES")
        cls.product = cls.product_a
        cls.product.ssa_stat_code = "23080090T885"
        cls.product.ssa_goods_description = "Materias vegetales alimentación animal"

    def _invoice(self, partner, post=False):
        move = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": partner.id,
                "invoice_date": fields.Date.today(),
                "invoice_line_ids": [
                    Command.create({"product_id": self.product.id, "quantity": 23, "price_unit": 108.0}),
                    Command.create({"name": "línea en blanco", "quantity": 1, "price_unit": 0.0}),
                ],
            }
        )
        if post:
            move.action_post()
        return move

    def _render(self, move):
        return str(
            self.env["ir.qweb"]._render(
                "account.report_invoice_document",
                {"o": move, "docs": move, "lang": "es_ES", "company": move.company_id, "is_html_empty": is_html_empty},
            )
        )

    def test_detection(self):
        self.assertTrue(self.partner_canarias._ssa_is_canarias_address())
        self.assertFalse(self.partner_peninsula._ssa_is_canarias_address())
        # sin provincia: por CP
        no_state = self.env["res.partner"].create({"name": "Sin provincia", "country_id": self.env.ref("base.es").id, "zip": "38001"})
        no_state.state_id = False
        self.assertTrue(no_state._ssa_is_canarias_address())
        no_state.zip = "41001"
        self.assertFalse(no_state._ssa_is_canarias_address())
        # CP de Canarias pero fuera de España: no
        pt = self.env["res.partner"].create({"name": "Otro país", "country_id": self.env.ref("base.fr").id, "zip": "35000"})
        self.assertFalse(pt._ssa_is_canarias_address())

    def test_manual_invoice_canarias(self):
        move = self._invoice(self.partner_canarias)
        self.assertTrue(move.ssa_is_canarias)
        self.assertTrue(move._ssa_canarias_direct())
        self.assertTrue(move._ssa_is_canarias_invoice())
        # una fila por línea de producto (la línea en blanco no cuenta), con unidades por defecto
        self.assertEqual(len(move.ssa_canarias_line_ids), 1)
        row = move.ssa_canarias_line_ids
        self.assertEqual(row.units, 23)
        row.write({"container": "TESU1600455", "seal": "148185", "lot": "MZ0126", "destination": "LAS PALMAS"})
        move.action_post()
        html = self._render(move)
        for text in ("PARTIDA ESTADÍSTICA", "23080090T885", "NÚMERO DE UNIDADES", "TESU1600455", "148185", "MZ0126",
                     "LAS PALMAS", "Materias vegetales alimentación animal"):
            self.assertIn(text, html)
        annexes = self.env.ref("ssa2000_document_format.action_report_canarias_annexes_move_ssa2000")
        annex_html = annexes._render_qweb_html(annexes, move.ids)[0].decode()
        for text in ("TESU1600455", "148185", "Nº de referencia", move.name):
            self.assertIn(text, annex_html)
        rows = move._ssa_canarias_rows()
        self.assertEqual(rows[0]["product"], self.product)
        self.assertTrue(move._ssa_canarias_reference())

    def test_manual_invoice_peninsula(self):
        move = self._invoice(self.partner_peninsula, post=True)
        self.assertFalse(move.ssa_is_canarias)
        self.assertFalse(move._ssa_is_canarias_invoice())
        self.assertFalse(move.ssa_canarias_line_ids)
        self.assertNotIn("NÚMERO DE UNIDADES", self._render(move))

    def test_locked_after_post(self):
        move = self._invoice(self.partner_canarias)
        move.ssa_canarias_line_ids.container = "AAA"
        move.action_post()
        with self.assertRaises(UserError):
            move.ssa_canarias_line_ids.container = "BBB"
        with self.assertRaises(UserError):
            move.ssa_canarias_line_ids.unlink()
        move.button_draft()
        move.ssa_canarias_line_ids.container = "CCC"
        self.assertEqual(move.ssa_canarias_line_ids.container, "CCC")

    def test_already_posted_invoice_gets_rows_when_printing(self):
        """Factura confirmada antes de existir la función (FAC/2026/00019): se generan las filas al imprimir."""
        move = self._invoice(self.partner_canarias, post=True)
        move.ssa_canarias_line_ids.with_context(ssa_canarias_force=True).unlink()
        self.assertFalse(move.ssa_canarias_line_ids)
        self.assertIn("NÚMERO DE UNIDADES", self._render(move))
        self.assertEqual(len(move.ssa_canarias_line_ids), 1)

    def test_invoice_from_order_keeps_picking_route(self):
        move = self._invoice(self.partner_canarias)
        cls = type(move)
        original = cls._ssa_canarias_picking
        cls._ssa_canarias_picking = lambda m: self.env["stock.picking"].browse(1)
        try:
            self.assertFalse(move._ssa_canarias_direct())
            self.assertTrue(move._ssa_is_canarias_invoice())
        finally:
            cls._ssa_canarias_picking = original

    def test_missing_stat_code_warning(self):
        self.product.ssa_stat_code = False
        move = self._invoice(self.partner_canarias)
        self.assertTrue(move.ssa_canarias_warning)
