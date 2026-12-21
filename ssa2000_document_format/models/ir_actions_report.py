import io

from odoo import models
from odoo.tools.pdf import merge_pdf


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    def _render_qweb_pdf_prepare_streams(self, report_ref, data, res_ids=None):
        collected = super()._render_qweb_pdf_prepare_streams(report_ref, data, res_ids=res_ids)
        report = self._get_report(report_ref)
        if report.model != "account.move" or report.report_name.startswith("ssa2000_document_format."):
            return collected
        annexes_report = self.env.ref("ssa2000_document_format.action_report_canarias_annexes_ssa2000")
        annexes_move_report = self.env.ref("ssa2000_document_format.action_report_canarias_annexes_move_ssa2000")
        for move in self.env["account.move"].browse(list(collected)):
            values = collected[move.id]
            # Si el PDF viene de un adjunto guardado ya lleva los anexos
            if not values.get("stream") or (values.get("attachment") and report.attachment_use):
                continue
            picking = move._ssa_canarias_picking()
            if picking:
                annexes, record = annexes_report, picking
            elif move._ssa_canarias_direct():
                annexes, record = annexes_move_report, move
            else:
                continue
            # Las páginas de Canarias van con su propio formato (márgenes de 12 mm), no con el de la factura
            annexes_pdf, _fmt = annexes.with_context(report_pdf_no_attachment=True)._render_qweb_pdf(
                annexes, record.ids
            )
            values["stream"] = io.BytesIO(merge_pdf([values["stream"].getvalue(), annexes_pdf]))
        return collected

    _SSA_PURCHASE_MOVE_TYPES = ("in_invoice", "in_refund", "in_receipt")
    # «Invoice PDF» (account.account_invoices) se mantiene: es la factura normal de compra
    _SSA_PURCHASE_HIDDEN_REPORTS = (
        "account.account_invoices_without_payment",
        "account.action_account_original_vendor_bill",
    )

    def get_valid_action_reports(self, model, record_ids):
        """En facturas de compra el menú Imprimir ofrece «Autofactura» y la factura normal.

        «Autofactura» es para autoliquidaciones (posición REAGP) y proveedores agricultores; la factura normal
        («Invoice PDF»), para el resto de proveedores. Los redundantes (PDF without Payment, Original Bills)
        se ocultan cuando todos los registros seleccionados son de compra; «Autofactura» solo aparece si hay
        alguna de compra. Las facturas de venta no cambian.
        """
        valid = super().get_valid_action_reports(model, record_ids)
        if model != "account.move" or not record_ids:
            return valid
        moves = self.env["account.move"].browse(record_ids)
        purchase = moves.filtered(lambda m: m.move_type in self._SSA_PURCHASE_MOVE_TYPES)
        selfbilling = self.env.ref("ssa2000_document_format.action_report_self_billing_ssa2000", raise_if_not_found=False)
        hidden = set()
        if purchase == moves:
            hidden = {
                r.id
                for xmlid in self._SSA_PURCHASE_HIDDEN_REPORTS
                if (r := self.env.ref(xmlid, raise_if_not_found=False))
            }
        if selfbilling and not purchase:
            hidden.add(selfbilling.id)
        return [rid for rid in valid if rid not in hidden]
