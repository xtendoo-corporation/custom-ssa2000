import re

from odoo import api, fields, models


class AccountMove(models.Model):
    _inherit = "account.move"

    ssa_withholding_base = fields.Selection(
        [("base", "Base imponible"), ("base_iva", "Base imponible + IVA")],
        string="Retención sobre",
        copy=True,
        help="Base sobre la que se calcula la retención (IRPF) de la autofactura. "
        "Al elegirla se pone el impuesto correspondiente en todas las líneas.",
    )

    ssa_refund_reason = fields.Char(
        string="Motivo de la rectificación",
        copy=False,
        help="Texto libre que se imprime en el PDF de la factura rectificativa.",
    )

    def _ssa_canarias_picking(self):
        """Albarán de Canarias del que procede la factura (None si no es una factura de venta de Canarias)."""
        self.ensure_one()
        if self.move_type != "out_invoice":
            return self.env["stock.picking"]
        orders = self.invoice_line_ids.sale_line_ids.order_id
        return orders.picking_ids.filtered(lambda p: p.state != "cancel" and p.ssa_is_canarias)[:1]

    @api.onchange("ssa_withholding_base")
    def _onchange_ssa_withholding_base(self):
        if not self.ssa_withholding_base:
            return
        domain = [("type_tax_use", "=", "purchase"), ("company_id", "=", self.company_id.id)]
        tax_base = self.env["account.tax"].search(domain + [("name", "=", "2% WHI")], limit=1)
        tax_base_iva = self.env["account.tax"].search(domain + [("name", "=", "2% WHI s/ base + IVA")], limit=1)
        target = tax_base if self.ssa_withholding_base == "base" else tax_base_iva
        if not target:
            return
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            others = line.tax_ids.filtered(lambda t: t._origin.id not in (tax_base | tax_base_iva).ids)
            line.tax_ids = others | target

    def _ssa_refund_reason(self):
        """Motivo de la rectificativa: texto libre; si falta, el del asistente de reversión (campo ref)."""
        self.ensure_one()
        if self.ssa_refund_reason:
            return self.ssa_refund_reason
        return re.sub(r"^(Reversión de|Reversal of):\s*[^,]*,?\s*", "", self.ref or "")

    def _ssa_lots(self):
        """Lotes de todas las líneas de la factura, sin repetir."""
        self.ensure_one()
        lots = []
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            lots += line._ssa_get_weights()["lots"]
        return list(dict.fromkeys(lots))
