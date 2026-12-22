import re

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date


class AccountMove(models.Model):
    _inherit = "account.move"

    ssa_withholding_base = fields.Selection(
        [("base", "Base imponible"), ("base_iva", "Base imponible + IVA")],
        string="Retención sobre",
        copy=True,
        help="Base sobre la que se calcula la retención (IRPF) de la autofactura. "
        "Al elegirla se pone el impuesto correspondiente en todas las líneas.",
    )

    ssa_accounting_ref = fields.Char(
        string="Referencia contable",
        copy=False,
        index="btree_not_null",
        tracking=True,
        help="Número que se asigna a cada factura de compra para archivarla en papel "
        "(el que se escribe en rojo junto a «contabilizado»).",
    )

    ssa_refund_reason = fields.Char(
        string="Motivo de la rectificación",
        copy=False,
        help="Texto libre que se imprime en el PDF de la factura rectificativa.",
    )

    ssa_is_canarias = fields.Boolean(
        string="Destino Canarias",
        compute="_compute_ssa_is_canarias",
        store=True,
        readonly=False,
        help="Se marca solo si el cliente o la dirección de entrega es de Canarias (Las Palmas, Santa Cruz de "
        "Tenerife o CP 35xxx/38xxx); se puede cambiar a mano. En una factura sin pedido ni albarán de Canarias "
        "activa la pestaña «Datos Canarias» y las 4 páginas del PDF.",
    )
    ssa_canarias_line_ids = fields.One2many(
        "ssa.canarias.line", "invoice_id", string="Datos de envío a Canarias", copy=False
    )
    ssa_canarias_warning = fields.Char(compute="_compute_ssa_canarias_warning")

    @api.depends("move_type", "partner_id.state_id", "partner_id.zip", "partner_id.country_id",
                 "partner_shipping_id.state_id", "partner_shipping_id.zip", "partner_shipping_id.country_id")
    def _compute_ssa_is_canarias(self):
        for move in self:
            move.ssa_is_canarias = move.move_type == "out_invoice" and any(
                p._ssa_is_canarias_address() for p in (move.partner_shipping_id | move.partner_id)
            )

    @api.depends("ssa_canarias_line_ids.product_id.ssa_stat_code")
    def _compute_ssa_canarias_warning(self):
        for move in self:
            missing = move.ssa_canarias_line_ids.product_id.filtered(lambda p: not p.ssa_stat_code)
            move.ssa_canarias_warning = (
                self.env._("Falta la partida estadística en el producto: %s", ", ".join(missing.mapped("display_name")))
                if missing
                else False
            )

    ssa_is_self_billing = fields.Boolean(
        string="Autoliquidación",
        compute="_compute_ssa_is_self_billing",
        help="Factura de compra de autoliquidación (posición fiscal REAGP; el diario COMP lo usan todas las compras): no lleva el número de "
        "factura del proveedor obligatorio.",
    )

    @api.depends("move_type", "fiscal_position_id.name")
    def _compute_ssa_is_self_billing(self):
        for move in self:
            move.ssa_is_self_billing = (
                move.move_type in ("in_invoice", "in_refund")
                and "REAGP" in (move.fiscal_position_id.name or "").upper()
            )

    def _post(self, soft=True):
        for move in self.filtered(
            lambda m: m.move_type in ("in_invoice", "in_refund") and not m.ref and not m.ssa_is_self_billing
        ):
            raise UserError(
                self.env._(
                    "Indica el «Nº de factura del proveedor» antes de confirmar la factura de compra %s "
                    "(solo las autoliquidaciones no lo necesitan).",
                    move.display_name,
                )
            )
        return super()._post(soft=soft)

    def _ssa_payment_info(self):
        """Forma(s) y fecha de pago reales de la factura (lista vacía si no hay ningún pago registrado)."""
        self.ensure_one()
        payments = self._get_reconciled_payments().filtered(lambda p: p.state not in ("draft", "canceled", "rejected"))
        info = []
        for payment in payments.sorted(lambda p: (p.date, p.id)):
            label = payment._ssa_payment_method_label()
            detail = ""
            if payment.promissory_note:
                parts = []
                if payment.ssa_promissory_number:
                    parts.append(self.env._("nº %s", payment.ssa_promissory_number))
                if payment.date_due:
                    parts.append(
                        self.env._(
                            "vencimiento %s", format_date(self.env, payment.date_due, lang_code="es_ES")
                        )
                    )
                detail = ", ".join(parts)
            info.append({"method": label, "detail": detail, "date": payment.date, "payment": payment})
        return info

    def _ssa_payment_text(self):
        """Texto del pie: «Forma de pago: Pagaré nº 27.001, vencimiento 20/12/2026 · Pagada el 15/12/2026»."""
        self.ensure_one()
        info = self._ssa_payment_info()
        if not info:
            return ""
        chunks = [f"{i['method']} {i['detail']}".strip() for i in info]
        text = " + ".join(chunks)
        if self.payment_state in ("paid", "in_payment"):
            text += " · " + self.env._(
                "Pagada el %s", format_date(self.env, max(i["date"] for i in info), lang_code="es_ES")
            )
        return text

    def _ssa_canarias_picking(self):
        """Albarán de Canarias del que procede la factura (None si no es una factura de venta de Canarias)."""
        self.ensure_one()
        if self.move_type != "out_invoice":
            return self.env["stock.picking"]
        orders = self.invoice_line_ids.sale_line_ids.order_id
        return orders.picking_ids.filtered(lambda p: p.state != "cancel" and p.ssa_is_canarias)[:1]

    def _ssa_canarias_direct(self):
        """Factura de Canarias sin albarán de Canarias: los datos se rellenan en la propia factura."""
        self.ensure_one()
        return self.move_type == "out_invoice" and self.ssa_is_canarias and not self._ssa_canarias_picking()

    def _ssa_is_canarias_invoice(self):
        self.ensure_one()
        return bool(self._ssa_canarias_picking()) or self._ssa_canarias_direct()

    def _ssa_prepare_canarias_lines(self):
        """Una fila de datos de Canarias por línea de producto que aún no la tenga (unidades y kg por defecto)."""
        self.ensure_one()
        existing = self.ssa_canarias_line_ids.invoice_line_id
        kg = self.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
        vals = []
        for line in self.invoice_line_ids.filtered(lambda l: l.display_type == "product" and l.product_id):
            if line in existing:
                row = self.ssa_canarias_line_ids.filtered(lambda r: r.invoice_line_id == line)[:1]
                if row.product_id != line.product_id:
                    row.product_id = line.product_id
                continue
            uom = line.product_uom_id
            net_kg = 0.0
            if kg and uom and uom._has_common_reference(kg):
                net_kg = uom._compute_quantity(line.quantity, kg, raise_if_failure=False)
            vals.append(
                {
                    "invoice_id": self.id,
                    "invoice_line_id": line.id,
                    "product_id": line.product_id.id,
                    "units": line.quantity if not net_kg else 0.0,
                    "net_kg": net_kg,
                    "sequence": line.sequence,
                }
            )
        if vals:
            self.env["ssa.canarias.line"].with_context(ssa_canarias_force=True).create(vals)

    def action_ssa_prepare_canarias(self):
        for move in self:
            move._ssa_prepare_canarias_lines()
        return True

    @api.model_create_multi
    def create(self, vals_list):
        moves = super().create(vals_list)
        moves._ssa_sync_canarias_lines()
        return moves

    def write(self, vals):
        res = super().write(vals)
        if {"invoice_line_ids", "ssa_is_canarias", "partner_id", "partner_shipping_id"} & vals.keys():
            self._ssa_sync_canarias_lines()
        return res

    def _ssa_sync_canarias_lines(self):
        """En borrador, las facturas de Canarias directas tienen su fila de datos por cada línea de producto."""
        for move in self.filtered(lambda m: m.state == "draft" and m._ssa_canarias_direct()):
            move._ssa_prepare_canarias_lines()

    def _ssa_canarias_rows(self):
        """Filas de datos para las páginas de anexos (mismo formato que en el albarán)."""
        self.ensure_one()
        if self.state == "draft":
            self._ssa_prepare_canarias_lines()
        else:
            self.sudo()._ssa_prepare_canarias_lines()
        return [{"line": l, "product": l.product_id} for l in self.ssa_canarias_line_ids]

    def _ssa_canarias_invoice_number(self):
        self.ensure_one()
        return self.name

    def _ssa_canarias_reference(self):
        """Nº de referencia del Anexo IV: la parte final numérica del número de factura (26.385 -> 385)."""
        self.ensure_one()
        groups = re.findall(r"\d+", self.name or "")
        return str(int(groups[-1])) if groups else ""

    def _ssa_canarias_date_text(self):
        self.ensure_one()
        date = self.invoice_date or fields.Date.context_today(self)
        return format_date(self.env, date, lang_code="es_ES", date_format="d 'de' MMMM 'de' y")

    @api.model
    def _ssa_escudo_data_uri(self):
        return self.env["stock.picking"]._ssa_escudo_data_uri()

    def _ssa_canarias_lines_for(self, invoice_line):
        """Líneas de envío a Canarias (unidades, contenedor, precinto, lote, destino) del producto de la línea."""
        self.ensure_one()
        if not invoice_line.product_id:
            return self.env["ssa.canarias.line"]
        picking = self._ssa_canarias_picking()
        if picking:
            rows = picking._ssa_canarias_rows()
            return self.env["ssa.canarias.line"].union(
                *[r["line"] for r in rows if r["product"] == invoice_line.product_id]
            )
        if self._ssa_canarias_direct():
            self._ssa_canarias_rows()
            return self.ssa_canarias_line_ids.filtered(lambda l: l.invoice_line_id == invoice_line)
        return self.env["ssa.canarias.line"]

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
        # Los impuestos se localizan por su nombre original: la traducción puede ser distinta.
        Tax = self.env["account.tax"].with_context(lang="en_US")
        tax_base = Tax.search(domain + [("name", "=", "2% WHI")], limit=1)
        tax_base_iva = Tax.search(domain + [("name", "=", "2% WHI s/ base + IVA")], limit=1)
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
            move.ssa_withholding_base = "base_iva" if tax.with_context(lang="en_US").name == "2% WHI s/ base + IVA" else "base"
            move._ssa_apply_withholding_tax(tax)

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
