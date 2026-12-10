from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaleOrder(models.Model):
    _inherit = "sale.order"

    ssa_albaran_number = fields.Char(
        string="Nº albarán",
        copy=False,
        index=True,
        help="Número del talonario. Al confirmar el pedido, el nombre pasa a ser "
        "VTA/<año>/<Nº albarán>. Si está vacío se usa la secuencia habitual.",
    )

    _ssa_albaran_number_uniq = models.Constraint(
        "unique(company_id, ssa_albaran_number)",
        "El Nº de albarán ya existe en otro pedido.",
    )

    @api.constrains("ssa_albaran_number")
    def _check_ssa_albaran_number(self):
        for order in self:
            number = order.ssa_albaran_number
            if number and (number != number.strip() or "/" in number):
                raise ValidationError(
                    _("El Nº de albarán no puede llevar espacios en los extremos ni '/'.")
                )

    def _ssa_albaran_name(self):
        self.ensure_one()
        year = (self.date_order or fields.Datetime.now()).year
        return "VTA/%s/%s" % (year, self.ssa_albaran_number.strip())

    def action_confirm(self):
        res = super().action_confirm()
        for order in self.filtered("ssa_albaran_number"):
            name = order._ssa_albaran_name()
            if order.name != name:
                order.name = name
        return res
