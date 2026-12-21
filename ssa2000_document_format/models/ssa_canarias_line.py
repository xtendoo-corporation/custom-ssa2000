from odoo import api, fields, models
from odoo.exceptions import UserError


class SsaCanariasLine(models.Model):
    _name = "ssa.canarias.line"
    _description = "Línea de envío a Canarias"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    picking_id = fields.Many2one("stock.picking", ondelete="cascade", index=True)
    move_id = fields.Many2one("stock.move", string="Movimiento", ondelete="set null")
    invoice_id = fields.Many2one(
        "account.move", string="Factura", ondelete="cascade", index="btree_not_null"
    )
    invoice_line_id = fields.Many2one(
        "account.move.line", string="Línea de factura", ondelete="cascade", index="btree_not_null"
    )
    product_id = fields.Many2one("product.product", string="Producto", required=True)
    stat_code = fields.Char(string="Partida estadística", related="product_id.ssa_stat_code")
    units = fields.Float(string="Nº de unidades / bultos", digits=(16, 2))
    net_kg = fields.Float(string="Kg netos", digits=(16, 0))
    container = fields.Char(string="Nº de contenedor")
    seal = fields.Char(string="Nº de precinto")
    lot = fields.Char(string="Lote")
    destination = fields.Char(string="Destino")

    _picking_or_invoice = models.Constraint(
        "CHECK(picking_id IS NOT NULL OR invoice_id IS NOT NULL)",
        "La línea de Canarias debe pertenecer a un albarán o a una factura.",
    )

    def _ssa_check_invoice_unlocked(self):
        """Con la factura confirmada los datos de Canarias quedan bloqueados (hay que volver a borrador)."""
        if self.env.context.get("ssa_canarias_force"):
            return
        if self.invoice_id.filtered(lambda m: m.state != "draft"):
            raise UserError(
                self.env._(
                    "Los datos de Canarias de una factura confirmada no se pueden modificar. "
                    "Restablézcala a borrador para cambiarlos."
                )
            )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._ssa_check_invoice_unlocked()
        return records

    def write(self, vals):
        self._ssa_check_invoice_unlocked()
        return super().write(vals)

    def unlink(self):
        self._ssa_check_invoice_unlocked()
        return super().unlink()
