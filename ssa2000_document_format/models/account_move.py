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

    def _ssa_canarias_picking(self):
        """Albarán de Canarias del que procede la factura (None si no es una factura de venta de Canarias)."""
        self.ensure_one()
        if self.move_type != "out_invoice":
            return self.env["stock.picking"]
        orders = self.invoice_line_ids.sale_line_ids.order_id
        return orders.picking_ids.filtered(lambda p: p.state != "cancel" and p.ssa_is_canarias)[:1]

    def _ssa_apply_withholding_tax(self, target):
        """Pone `target` como única retención en las líneas de producto."""
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
            others = line.tax_ids.filtered(
                lambda t: not (t.type_tax_use == "purchase" and t.amount_type == "percent" and t.amount < 0)
            )
            line.tax_ids = others | target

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
        self._ssa_apply_withholding_tax(target)

    @api.onchange("partner_id")
    def _onchange_partner_ssa_withholding(self):
        """Con la retención configurada en el proveedor, se pone sola en las líneas."""
        for move in self:
            if move.move_type not in ("in_invoice", "in_refund") or not move.partner_id:
                continue
            tax = move.partner_id.with_company(move.company_id).ssa_withholding_tax_id
            if not tax:
                continue
            move.ssa_withholding_base = "base_iva" if tax.name == "2% WHI s/ base + IVA" else "base"
            move._ssa_apply_withholding_tax(tax)

    def _ssa_refund_reason(self):
        """Motivo del abono sin el prefijo que añade Odoo ("Reversión de: INV/..., motivo")."""
        self.ensure_one()
        ref = self.ref or ""
        return re.sub(r"^(Reversión de|Reversal of):\s*[^,]*,\s*", "", ref)
