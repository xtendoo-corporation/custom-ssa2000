import re

from odoo import api, fields, models

# Línea que dejó la migración desde Empre001 en las notas del contacto.
_ORIGIN_LINE_RE = re.compile(
    r"Retenci[oó]n IRPF origen:\s*(?P<pct>\d+(?:[.,]\d+)?)\s*%\s*\(aplicar sobre\s*(?P<flag>\d+)\)",
    re.IGNORECASE,
)
# Impuesto de retención "genérico" de la compañía (p. ej. "15% WHI", no "15% WHI worker").
_GENERIC_WHI_RE = re.compile(r"^\d+(?:\.\d+)?% WHI$")


class ResPartner(models.Model):
    _inherit = "res.partner"

    ssa_withholding_tax_id = fields.Many2one(
        "account.tax",
        string="Retención a aplicar",
        company_dependent=True,
        domain="[('type_tax_use', '=', 'purchase'), ('amount', '<', 0)]",
        check_company=True,
        help="Impuesto de retención (IRPF) que se pone solo en las facturas de proveedor "
        "y autofacturas de este contacto.",
    )

    # ------------------------------------------------------------------
    # Migración de la retención que vino como texto en las notas
    # ------------------------------------------------------------------
    @api.model
    def _ssa_withholding_tax_for(self, company, pct, flag, base_map):
        """Devuelve (impuesto, motivo_si_no_se_puede). Nunca adivina."""
        Tax = self.env["account.tax"].with_company(company).with_context(lang="en_US", active_test=True)
        taxes = Tax.search(
            [
                ("company_id", "=", company.id),
                ("type_tax_use", "=", "purchase"),
                ("amount_type", "=", "percent"),
                ("amount", "=", -pct),
            ]
        )
        generic = taxes.filtered(lambda t: _GENERIC_WHI_RE.match(t.name or ""))
        # La variante sobre base + IVA tiene otro importe (-2,24), se busca por nombre.
        base_iva = Tax.search(
            [
                ("company_id", "=", company.id),
                ("type_tax_use", "=", "purchase"),
                ("name", "=", "%g%% WHI s/ base + IVA" % pct),
            ]
        )
        if base_iva and generic:
            # Hay dos variantes (sobre base / sobre base + IVA): el indicador decide.
            kind = (base_map or {}).get(flag)
            if not kind:
                return None, "indicador 'aplicar sobre %s' sin interpretar (hay variante sobre base e IVA)" % flag
            tax = generic if kind == "base" else base_iva
        else:
            if flag != "0":
                return None, "indicador 'aplicar sobre %s' no previsto" % flag
            tax = generic
        if len(tax) != 1:
            return None, "%d impuestos de compra candidatos para %s%%" % (len(tax), pct)
        return tax, None

    @api.model
    def _ssa_migrate_withholding_from_notes(self, dry_run=True, base_map=None, domain=None):
        """Pasa "Retención IRPF origen: N% (aplicar sobre X)" de las notas a ssa_withholding_tax_id.

        :param dry_run: True = no escribe nada, solo informa.
        :param base_map: interpretación del indicador, p. ej. {"0": "base", "1": "base_iva"}.
            Sin él, solo se migran las retenciones sin ambigüedad.
        :return: dict con listas 'applied' y 'skipped' de (partner, texto, impuesto|motivo).
        """
        result = {"applied": [], "skipped": []}
        partners = self.with_context(active_test=False).search(
            [("comment", "ilike", "Retención IRPF origen")] + (domain or [])
        )
        companies = self.env["res.company"].search([])
        for partner in partners:
            text = (partner.comment or "").strip()
            matches = list(_ORIGIN_LINE_RE.finditer(partner.comment or ""))
            if len(matches) != 1:
                result["skipped"].append((partner, text, "texto no interpretable (%d coincidencias)" % len(matches)))
                continue
            match = matches[0]
            pct = float(match["pct"].replace(",", "."))
            per_company, reason = {}, None
            for company in companies:
                tax, reason = self._ssa_withholding_tax_for(company, pct, match["flag"], base_map)
                if not tax:
                    break
                per_company[company] = tax
            if reason:
                result["skipped"].append((partner, match.group(0), reason))
                continue
            if not dry_run:
                for company, tax in per_company.items():
                    partner.with_company(company).ssa_withholding_tax_id = tax
                partner.comment = self._ssa_strip_origin_line(partner.comment)
            result["applied"].append((partner, match.group(0), ", ".join(t.display_name for t in per_company.values())))
        return result

    @api.model
    def _ssa_strip_origin_line(self, comment):
        """Quita la línea de retención del HTML de las notas (el resto se conserva tal cual)."""
        new = re.sub(r"(\r?\n)?[ \t]*" + _ORIGIN_LINE_RE.pattern, "", comment or "", flags=re.IGNORECASE)
        return new

    def _ssa_is_canarias_address(self):
        """Dirección de Canarias: provincia Las Palmas / Santa Cruz de Tenerife o, sin provincia, CP 35xxx / 38xxx.

        l10n_es_toponyms rellena la provincia a partir del CP, pero hay contactos con CP y sin provincia.
        """
        self.ensure_one()
        if self.state_id:
            return self.state_id.code in ("GC", "TF") and self.state_id.country_id.code == "ES"
        in_spain = not self.country_id or self.country_id.code == "ES"
        return in_spain and bool(re.match(r"^(35|38)\d{3}$", (self.zip or "").strip()))
