# -*- coding: utf-8 -*-
"""Muestra en consola los pronosticos de los primeros dias del Mundial."""
import csv
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
hasta = sys.argv[1] if len(sys.argv) > 1 else "2026-06-13"

with open(os.path.join(BASE, "reports", "partidos_grupos_2026.csv"),
          encoding="utf-8") as f:
    rows = list(csv.DictReader(f))

for r in rows:
    if r["fecha"] <= hasta:
        print(f"  {r['fecha']} [{r['grupo']}] {r['local']} vs {r['visita']} "
              f"({r['ciudad']}): 1={float(r['p_gana_local']):.0%} "
              f"X={float(r['p_empate']):.0%} 2={float(r['p_gana_visita']):.0%} "
              f"-> {r['marcador_mas_probable']}")
