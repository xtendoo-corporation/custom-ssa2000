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
        """Método de pago real (nunca el nombre del banco del diario).

        El método de pago de Odoo es siempre «Pago manual», así que se deduce:
        pagaré (marca del pago) → «Pagaré»; diario de Visa → «Tarjeta Visa»; diario de
        talones → «Talón»; diario de caja → «Efectivo»; diario de banco → «Transferencia».
        Respaldo: cualquier otro tipo de diario (general, etc.) → «Transferencia».
        """
        self.ensure_one()
        if self.promissory_note:
            return self.env._("Pagaré")
        journal = self.journal_id
        text = f"{journal.name or ''} {journal.code or ''}".lower()
        if "visa" in text:
            return self.env._("Tarjeta Visa")
        if "talon" in text or "talón" in text:
            return self.env._("Talón")
        if journal.type == "cash":
            return self.env._("Efectivo")
        return self.env._("Transferencia")


class AccountPaymentRegister(models.TransientModel):
    _inherit = "account.payment.register"

    def _create_payment_vals_from_wizard(self, batch_result):
        vals = super()._create_payment_vals_from_wizard(batch_result)
        if self.promissory_note and self.ssa_promissory_number:
            vals["ssa_promissory_number"] = self.ssa_promissory_number
        return vals
