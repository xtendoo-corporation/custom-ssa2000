from odoo import api, fields, models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    ssa_gross_weight = fields.Float(string="Tn. bruto", digits=(16, 3), copy=False)
    ssa_tare_weight = fields.Float(string="Tn. tara", digits=(16, 3), copy=False)
    ssa_net_weight = fields.Float(
        string="Tn. neto", digits=(16, 3), compute="_compute_ssa_net_weight"
    )

    @api.depends("ssa_gross_weight", "ssa_tare_weight", "product_uom_qty")
    def _compute_ssa_net_weight(self):
        for line in self:
            if line.ssa_gross_weight or line.ssa_tare_weight:
                line.ssa_net_weight = line.ssa_gross_weight - line.ssa_tare_weight
            else:
                line.ssa_net_weight = line.product_uom_qty

    @api.onchange("ssa_gross_weight", "ssa_tare_weight")
    def _onchange_ssa_weights(self):
        for line in self:
            if line.ssa_gross_weight or line.ssa_tare_weight:
                line.product_uom_qty = max(
                    line.ssa_gross_weight - line.ssa_tare_weight, 0.0
                )
