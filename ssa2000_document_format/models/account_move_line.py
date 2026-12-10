from odoo import models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    def _get_computed_taxes(self):
        """En facturas de proveedor añade la retención configurada en el contacto."""
        taxes = super()._get_computed_taxes()
        move = self.move_id
        if move.move_type in ("in_invoice", "in_refund") and move.partner_id:
            retention = move.partner_id.with_company(move.company_id).ssa_withholding_tax_id
            if retention:
                taxes |= retention
        return taxes

    def _ssa_get_pickings(self):
        """Albaranes de salida validados que originaron esta línea de factura."""
        self.ensure_one()
        return self.sale_line_ids.move_ids.picking_id.filtered(
            lambda p: p.state == "done" and p.picking_type_code == "outgoing"
        ).sorted("date_done")

    def _ssa_get_weights(self):
        """Pesajes (bruto, tara, neto) y lotes de los movimientos de entrega de la línea."""
        self.ensure_one()
        moves = self._ssa_get_pickings().move_ids.filtered(
            lambda m: m.sale_line_id in self.sale_line_ids and m.state == "done"
        )
        gross = sum(moves.mapped("ssa_gross_weight"))
        tare = sum(moves.mapped("ssa_tare_weight"))
        lots = moves.move_line_ids.lot_id.mapped("name")
        origin_lots = [p.ssa_origin_lot for p in moves.picking_id if p.ssa_origin_lot]
        units = sum(moves.mapped("ssa_units"))
        return {
            "units": units,
            "has_weights": bool(gross or tare),
            "gross": gross,
            "tare": tare,
            "net": gross - tare,
            "lots": list(dict.fromkeys(lots + origin_lots)),
        }

    def _ssa_tax_percent_label(self):
        """Porcentaje de los impuestos de la línea (4%) en lugar de la etiqueta interna (4% B)."""
        self.ensure_one()
        taxes = self.tax_ids
        if taxes and all(tax.amount_type == "percent" for tax in taxes):
            return ", ".join("%g%%" % tax.amount for tax in taxes)
        return ", ".join(tax.tax_label for tax in taxes if tax.tax_label)
