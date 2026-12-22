from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestPartnerWithholding(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        Tax = cls.env["account.tax"]

        def mk(name, amount):
            tax = Tax.with_context(lang="en_US").search(
                [("name", "=", name), ("type_tax_use", "=", "purchase"), ("company_id", "=", cls.company.id)]
            )
            return tax[:1] or Tax.create(
                {
                    "name": name,
                    "amount": amount,
                    "amount_type": "percent",
                    "type_tax_use": "purchase",
                    "company_id": cls.company.id,
                }
            )

        cls.tax2 = mk("2% WHI", -2)
        cls.tax2_iva = mk("2% WHI s/ base + IVA", -2.24)
        cls.tax15 = mk("15% WHI", -15)
        cls.vat = Tax.create(
            {"name": "IVA test", "amount": 12, "type_tax_use": "purchase", "company_id": cls.company.id}
        )
        Partner = cls.env["res.partner"]

        def mkp(name, pct, flag):
            return Partner.create(
                {
                    "name": name,
                    "comment": "<p>Migrado de Empre001. Cód. origen: 1\\nContacto: X\\n"
                    "Retención IRPF origen: %s%% (aplicar sobre %s)</p>" % (pct, flag),
                }
            )

        cls.p15 = mkp("P15", 15, 0)
        cls.p2_0 = mkp("P2-0", 2, 0)
        cls.p2_1 = mkp("P2-1", 2, 1)
        cls.p33 = mkp("P33", 33, 0)  # no hay impuesto del 33%
        cls.p15_1 = mkp("P15-1", 15, 1)  # indicador no previsto

    def _run(self, **kw):
        res = self.env["res.partner"]._ssa_migrate_withholding_from_notes(
            domain=[("id", "in", (self.p15 | self.p2_0 | self.p2_1 | self.p33 | self.p15_1).ids)], **kw
        )
        return {p: info for state in ("applied", "skipped") for p, _t, info in res[state]}, res

    def test_dry_run_changes_nothing(self):
        _, res = self._run(dry_run=True)
        self.assertEqual(len(res["applied"]), 1)  # solo el 15% sin ambigüedad
        self.assertFalse(self.p15.ssa_withholding_tax_id)
        self.assertIn("Retención IRPF origen", self.p15.comment)

    def test_apply_without_map_leaves_ambiguous_empty(self):
        self._run(dry_run=False)
        self.assertEqual(self.p15.ssa_withholding_tax_id, self.tax15)
        self.assertNotIn("Retención IRPF origen", self.p15.comment)
        self.assertIn("Contacto: X", self.p15.comment)
        for partner in (self.p2_0, self.p2_1, self.p33, self.p15_1):
            self.assertFalse(partner.ssa_withholding_tax_id)
            self.assertIn("Retención IRPF origen", partner.comment)  # el texto no se toca

    def test_apply_with_map(self):
        self._run(dry_run=False, base_map={"0": "base", "1": "base_iva"})
        self.assertEqual(self.p2_0.ssa_withholding_tax_id, self.tax2)
        self.assertEqual(self.p2_1.ssa_withholding_tax_id, self.tax2_iva)
        self.assertFalse(self.p33.ssa_withholding_tax_id)

    def test_bill_gets_partner_withholding(self):
        self.p15.ssa_withholding_tax_id = self.tax15
        bill = self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.p15.id,
                "invoice_date": "2026-01-01",
                "invoice_line_ids": [
                    (0, 0, {"name": "x", "quantity": 1, "price_unit": 100, "tax_ids": [(6, 0, self.vat.ids)]})
                ],
            }
        )
        # Al crear con tax_ids explícito se respeta; el onchange pone la retención en las líneas existentes
        bill._onchange_partner_ssa_withholding()
        self.assertIn(self.tax15, bill.invoice_line_ids.tax_ids)
        self.assertIn(self.vat, bill.invoice_line_ids.tax_ids)
        # Una línea nueva sin impuestos explícitos también la recibe
        line = self.env["account.move.line"].new({"move_id": bill.id, "display_type": "product"})
        self.assertIn(self.tax15, line._get_computed_taxes())

    def test_onchanges_with_translated_tax_names(self):
        """Con el usuario en es_ES y los impuestos traducidos, la retención se sigue eligiendo bien."""
        self.env["res.lang"]._activate_lang("es_ES")
        self.tax2.with_context(lang="es_ES").name = "2% Ret IRPF"
        self.tax2_iva.with_context(lang="es_ES").name = "2% Ret IRPF s/ base + IVA"
        env = self.env(context=dict(self.env.context, lang="es_ES"))
        partner = env["res.partner"].create({"name": "Agricultor es_ES"})
        for tax, kind in ((self.tax2_iva, "base_iva"), (self.tax2, "base")):
            partner.with_company(self.company).ssa_withholding_tax_id = tax
            move = env["account.move"].new(
                {
                    "move_type": "in_invoice",
                    "partner_id": partner.id,
                    "company_id": self.company.id,
                    "invoice_line_ids": [(0, 0, {"name": "Maíz", "quantity": 1, "price_unit": 100})],
                }
            )
            move._onchange_partner_ssa_withholding()
            self.assertEqual(move.ssa_withholding_base, kind)
            self.assertEqual(move.invoice_line_ids.tax_ids._origin.filtered(lambda t: t.amount < 0), tax)
        for kind, tax in (("base_iva", self.tax2_iva), ("base", self.tax2)):
            move.ssa_withholding_base = kind
            move._onchange_ssa_withholding_base()
            self.assertEqual(move.invoice_line_ids.tax_ids._origin.filtered(lambda t: t.amount < 0), tax)
