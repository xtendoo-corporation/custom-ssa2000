from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged("post_install", "-at_install")
class TestReagpSelfBilling(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        Tax = cls.env["account.tax"]

        def mk(name, amount, **kw):
            return Tax.create(
                {"name": name, "amount": amount, "type_tax_use": "purchase", "company_id": cls.company.id, **kw}
            )

        cls.t21 = mk("21% G test", 21)
        cls.t10 = mk("10% S test", 10)
        cls.t4 = mk("4% G test", 4)
        cls.fp = cls.env["account.fiscal.position"].create({"name": "REAGP test", "company_id": cls.company.id})
        # Configuración heredada de prod: 12% agri solo desde 4% G; la retención desde todos
        cls.agri = Tax.search(
            [("name", "=", "12% agri"), ("type_tax_use", "=", "purchase"), ("company_id", "=", cls.company.id)]
        )
        if cls.agri:  # BD con datos reales: se parte de la configuración antigua (solo desde 4% G)
            cls.agri.write({"fiscal_position_ids": [(4, cls.fp.id)], "original_tax_ids": [(4, cls.t4.id)]})
        else:
            cls.agri = mk(
                "12% agri", 12, fiscal_position_ids=[(6, 0, cls.fp.ids)], original_tax_ids=[(6, 0, cls.t4.ids)]
            )
        cls.whi = mk(
            "2% WHI s/ base + IVA test",
            -2.24,
            fiscal_position_ids=[(6, 0, cls.fp.ids)],
            original_tax_ids=[(6, 0, (cls.t21 | cls.t10 | cls.t4).ids)],
        )
        cls.partner = cls.env["res.partner"].create({"name": "Agricultor test", "property_account_position_id": cls.fp.id})
        cls.product = cls.env["product.product"].create(
            {"name": "Paja test", "supplier_taxes_id": [(6, 0, cls.t4.ids)]}
        )

    def _bill(self, product=None, tax=None):
        vals = {"name": "Paja", "quantity": 1, "price_unit": 12000}
        if product:
            vals["product_id"] = product.id
        else:
            vals["tax_ids"] = [(6, 0, tax.ids)]
        return self.env["account.move"].create(
            {
                "move_type": "in_invoice",
                "partner_id": self.partner.id,
                "invoice_date": "2026-12-10",
                "fiscal_position_id": self.fp.id,
                "invoice_line_ids": [(0, 0, vals)],
            }
        )

    def _line_taxes(self, bill, tax):
        """Aplica la posición fiscal como lo hace el onchange al elegir el IVA por defecto."""
        line = bill.invoice_line_ids
        line.tax_ids = self.fp.map_tax(tax)
        return bill

    def test_mapping_added_by_migration(self):
        self.assertNotIn(self.t21, self.agri.original_tax_ids)
        self.env["account.tax"]._ssa_map_reagp_vat_to_agri()
        self.assertTrue((self.t21 | self.t10 | self.t4) <= self.agri.original_tax_ids)
        before = self.agri.original_tax_ids
        self.env["account.tax"]._ssa_map_reagp_vat_to_agri()  # idempotente
        self.assertEqual(self.agri.original_tax_ids, before)

    def test_free_text_line_without_product(self):
        self.env["account.tax"]._ssa_map_reagp_vat_to_agri()
        bill = self._line_taxes(self._bill(tax=self.t21), self.t21)
        self.assertEqual(bill.invoice_line_ids.tax_ids, self.agri | self.whi)
        self.assertAlmostEqual(bill.amount_untaxed, 12000)
        self.assertAlmostEqual(bill.amount_total, 13171.20, places=2)

    def test_free_text_line_fails_before_migration(self):
        bill = self._line_taxes(self._bill(tax=self.t21), self.t21)
        self.assertAlmostEqual(bill.amount_total, 11731.20, places=2)  # el fallo que se corrige

    def test_line_with_product(self):
        self.env["account.tax"]._ssa_map_reagp_vat_to_agri()
        bill = self._bill(product=self.product)
        self.assertAlmostEqual(bill.amount_total, 13171.20, places=2)

    def test_print_menu_purchase_vs_sale(self):
        Report = self.env["ir.actions.report"]
        std = [
            self.env.ref(x)
            for x in (
                "account.account_invoices",
                "account.account_invoices_without_payment",
                "account.action_account_original_vendor_bill",
            )
        ]
        auto = self.env.ref("ssa2000_document_format.action_report_self_billing_ssa2000")
        bill = self._bill(product=self.product)
        sale = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": self.partner.id,
                "invoice_line_ids": [(0, 0, {"name": "x", "quantity": 1, "price_unit": 1})],
            }
        )
        all_reports = Report.browse([r.id for r in std] + [auto.id])
        valid_bill = all_reports.get_valid_action_reports("account.move", bill.ids)
        self.assertIn(auto.id, valid_bill)
        # Factura normal (Invoice PDF) y Autofactura conviven; los redundantes se ocultan
        self.assertIn(self.env.ref("account.account_invoices").id, valid_bill)
        for r in std:
            if r.id != self.env.ref("account.account_invoices").id:
                self.assertNotIn(r.id, valid_bill)
        valid_sale = all_reports.get_valid_action_reports("account.move", sale.ids)
        self.assertNotIn(auto.id, valid_sale)
        self.assertIn(self.env.ref("account.account_invoices").id, valid_sale)
        self.assertIn(self.env.ref("account.account_invoices_without_payment").id, valid_sale)
