"""Migra la retención de las notas del contacto a "Retención a aplicar".

Uso (SIMULACIÓN por defecto, no escribe nada):
    odoo shell -d BD < migrate_partner_withholding.py
Variables de entorno:
    SSA_APPLY=1                      aplica de verdad (sin ella: dry-run)
    SSA_BASE_MAP=0:base,1:base_iva   interpretación de "aplicar sobre N" (opcional)
    SSA_REPORT=/ruta/informe.csv     informe CSV (por defecto /tmp/ssa_retenciones.csv)
"""
import csv
import os

apply_ = os.environ.get("SSA_APPLY") == "1"
base_map = dict(p.split(":") for p in os.environ.get("SSA_BASE_MAP", "").split(",") if p)
report = os.environ.get("SSA_REPORT", "/tmp/ssa_retenciones.csv")

res = env["res.partner"]._ssa_migrate_withholding_from_notes(dry_run=not apply_, base_map=base_map)
with open(report, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["estado", "partner_id", "nombre", "texto_origen", "impuesto_o_motivo"])
    for state in ("applied", "skipped"):
        for partner, text, info in res[state]:
            w.writerow([state, partner.id, partner.name, text, info])
if apply_:
    env.cr.commit()
print("%s: %d migrables, %d sin interpretar -> %s" % (
    "APLICADO" if apply_ else "SIMULACION", len(res["applied"]), len(res["skipped"]), report))
