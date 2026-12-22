from odoo import api, models


class AccountTax(models.Model):
    _inherit = "account.tax"

    @api.model
    def _ssa_create_irpf_base_iva_tax(self):
        """Crea, copiando el "2% WHI" de cada compañía, la retención del 2% sobre base + IVA 12%.

        El IVA agrario es del 12%, así que 2% de (base + 12% de base) equivale a un -2,24% de la base.
        Es idempotente: si el impuesto ya existe no hace nada.
        """
        name = "2% WHI s/ base + IVA"
        for company in self.env["res.company"].search([]):
            taxes = self.with_company(company).with_context(active_test=False, lang="en_US")
            if taxes.search([("name", "=", name), ("company_id", "=", company.id)]):
                continue
            source = taxes.search(
                [
                    ("name", "=", "2% WHI"),
                    ("type_tax_use", "=", "purchase"),
                    ("company_id", "=", company.id),
                ],
                limit=1,
            )
            if source:
                source.copy({"name": name, "amount": -2.24})

    @api.model
    def _ssa_map_reagp_vat_to_agri(self):
        """Las posiciones fiscales REAGP aplican también el IVA 12 % agrario a los demás IVA de compra.

        Hasta ahora solo mapeaban 0 %/2 %/4 % G al «12% agri». Una línea sin producto toma el IVA por defecto
        (21 % G) y la posición fiscal lo cambiaba solo por la retención, perdiendo el IVA agrario.
        Se añaden como impuestos originales del «12% agri» los mismos que ya mapean a la retención en cada
        posición fiscal REAGP. Idempotente.
        """
        for company in self.env["res.company"].search([]):
            taxes = self.with_company(company).with_context(active_test=False)
            agri = taxes.search(
                [("name", "=", "12% agri"), ("type_tax_use", "=", "purchase"), ("company_id", "=", company.id)]
            )
            for tax in agri:
                for position in tax.fiscal_position_ids:
                    withholdings = taxes.search(
                        [
                            ("type_tax_use", "=", "purchase"),
                            ("amount", "<", 0),
                            ("fiscal_position_ids", "in", position.id),
                            ("company_id", "=", company.id),
                        ]
                    )
                    missing = withholdings.original_tax_ids - tax.original_tax_ids
                    if missing:
                        tax.original_tax_ids = [(4, t.id) for t in missing]
