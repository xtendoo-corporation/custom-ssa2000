from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestSsaSaleOrder(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner = cls.env["res.partner"].create({"name": "Cliente SSA test"})
        cls.product = cls.env["product.product"].create(
            {"name": "Producto SSA", "type": "consu", "list_price": 10.0}
        )

    def _order(self, **vals):
        return self.env["sale.order"].create(
            {
                "partner_id": self.partner.id,
                "order_line": [
                    (0, 0, {"product_id": self.product.id, "product_uom_qty": 1})
                ],
                **vals,
            }
        )

    def test_name_from_albaran_number(self):
        order = self._order(ssa_albaran_number="12345")
        order.action_confirm()
        self.assertEqual(order.name, "VTA/%s/12345" % order.date_order.year)

    def test_empty_number_keeps_sequence(self):
        order = self._order()
        name_before = order.name
        order.action_confirm()
        # Sin Nº de albarán la confirmación no renombra el pedido (valga cual valga el prefijo de la secuencia).
        self.assertEqual(order.name, name_before)

    def test_unique_number(self):
        self._order(ssa_albaran_number="777")
        with self.assertRaises(Exception), self.cr.savepoint():
            self._order(ssa_albaran_number="777")

    def test_invalid_number(self):
        with self.assertRaises(ValidationError):
            self._order(ssa_albaran_number="1/2")

    def test_weights_to_picking(self):
        order = self._order()
        line = order.order_line
        line.ssa_gross_weight = 30.0
        line.ssa_tare_weight = 12.5
        line._onchange_ssa_weights()
        self.assertEqual(line.product_uom_qty, 17.5)
        self.assertEqual(line.ssa_net_weight, 17.5)
        order.action_confirm()
        move = order.picking_ids.move_ids
        self.assertEqual(move.ssa_gross_weight, 30.0)
        self.assertEqual(move.ssa_tare_weight, 12.5)
