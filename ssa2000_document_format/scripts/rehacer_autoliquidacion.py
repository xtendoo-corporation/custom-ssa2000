"""Rehace una autoliquidación (factura de compra REAGP) con el IVA agrario del 12 %.

Uso (SIMULACIÓN por defecto, no escribe nada):
    SSA_MOVE=COMP/2026/00008 odoo shell -d BD < rehacer_autoliquidacion.py
    SSA_APPLY=1 ...          aplica de verdad (pasa la factura a borrador, recalcula impuestos y la vuelve a publicar)

Antes hay que haber actualizado el módulo (-u ssa2000_document_format) para que la posición fiscal REAGP
mapee el 21 % al «12% agri». Solo toca la factura indicada. No pasa a borrador si tiene pagos conciliados.
"""
import os

apply_ = os.environ.get("SSA_APPLY") == "1"
move = env["account.move"].search([("name", "=", os.environ["SSA_MOVE"])]).ensure_one()
print("Antes:", move.name, move.state, "base", move.amount_untaxed, "total", move.amount_total)
if move.payment_state in ("paid", "in_payment", "partial"):
    raise SystemExit("La factura tiene pagos: desconciliar antes.")
was_posted = move.state == "posted"
if was_posted:
    move.button_draft()
env["account.tax"]._ssa_map_reagp_vat_to_agri()
for line in move.invoice_line_ids.filtered(lambda l: l.display_type == "product"):
    # recalcula impuestos aplicando la posición fiscal (con producto o sin él)
    line.tax_ids = line._get_computed_taxes()
print("Después (borrador):", "base", move.amount_untaxed, "IVA", move.amount_tax, "total", move.amount_total)
if apply_:
    if was_posted:
        move.action_post()
    env.cr.commit()
    print("APLICADO")
else:
    env.cr.rollback()
    print("SIMULACION (rollback)")
