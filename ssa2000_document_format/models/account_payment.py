from odoo import fields, models


class AccountPromissoryNoteMixin(models.AbstractModel):
    _inherit = "account.promissory.note.mixin"

    ssa_promissory_number = fields.Char(
        string="Nº de pagaré",
        copy=False,
        help="Número impreso en el pagaré. Es independiente del Memo del pago.",
    )


class AccountPayment(models.Model):
    _inherit = "account.payment"

    def _ssa_payment_method_label(self):
        """Forma de pago real: Pagaré / Efectivo / Transferencia (u otro diario, p. ej. Talón o Visa)."""
        self.ensure_one()
        if self.promissory_note:
            return self.env._("Pagaré")
        journal = self.journal_id
        if journal.type == "cash":
            return self.env._("Efectivo")
        if "transf" in (journal.name or "").lower():
            return self.env._("Transferencia")
        return journal.name or self.env._("Transferencia")


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def _create_payment_vals_from_wizard(self, batch_result):
        vals = super()._create_payment_vals_from_wizard(batch_result)
        if self.promissory_note and self.ssa_promissory_number:
            vals["ssa_promissory_number"] = self.ssa_promissory_number
        return vals
