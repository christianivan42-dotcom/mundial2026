# -*- coding: utf-8 -*-
"""
Compara el rendimiento del modelo CON y SIN las variables adicionales
(contexto avanzado + momentum) sobre los 192 partidos de 2014/2018/2022.

Asume que los datos de contexto_avanzado.json (PIB, valor mercado, etc.)
son representativos — lo cual es debatible para partidos de 2014, pero
sirve para medir si las variables agregan o restan poder predictivo.
"""
import math
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from wc_common import preparar_modelo, REPORTS
from simular_2026 import cargar_ajustes, cargar_contexto_avanzado, calcular_ajuste_avanzado


def comparar():
    ctx = preparar_modelo()
    modelo = ctx["modelo"]
    pwc = ctx["partidos_wc"]
    momentum = ctx.get("momentum", {})
    ajustes = cargar_ajustes()
    ctx_avanzado = cargar_contexto_avanzado()
    pesos = ajustes.get("contexto_avanzado_pesos", {})
    mom_factor = ajustes.get("momentum_factor", 0.0)

    # Resultados sin mejoras (solo Elo crudo)
    ll_base, ok_base, n = 0.0, 0, 0
    # Resultados con mejoras (Elo + av avanzado + momentum)
    ll_mejorado, ok_mejorado = 0.0, 0

    for anio in ("2014", "2018", "2022"):
        for fila, ra, rb in pwc[anio]:
            ga, gb = int(fila["home_score"]), int(fila["away_score"])
            a, b = fila["home_team"], fila["away_team"]

            # --- modelo base (solo Elo) ---
            pw, pd, pl = modelo.probs_1x2(ra, rb)
            real = 0 if ga > gb else (1 if ga == gb else 2)
            p_real_b = max((pw, pd, pl)[real], 1e-12)
            ll_base += -math.log(p_real_b)
            pred_b = max(range(3), key=lambda i: (pw, pd, pl)[i])
            if pred_b == real:
                ok_base += 1
            n += 1

            # --- modelo mejorado (Elo + contexto avanzado + momentum) ---
            ra_m = ra + calcular_ajuste_avanzado(a, ctx_avanzado, pesos) + mom_factor * momentum.get(a, 0.0)
            rb_m = rb + calcular_ajuste_avanzado(b, ctx_avanzado, pesos) + mom_factor * momentum.get(b, 0.0)
            pw_m, pd_m, pl_m = modelo.probs_1x2(ra_m, rb_m)
            p_real_m = max((pw_m, pd_m, pl_m)[real], 1e-12)
            ll_mejorado += -math.log(p_real_m)
            pred_m = max(range(3), key=lambda i: (pw_m, pd_m, pl_m)[i])
            if pred_m == real:
                ok_mejorado += 1

    ll_base /= n
    ll_mejorado /= n
    ac_base = 100 * ok_base / n
    ac_mejorado = 100 * ok_mejorado / n

    print(f"Partidos evaluados: {n}")
    print()
    print(f"{'Métrica':<20} {'Base (solo Elo)':<20} {'Mejorado':<20} {'Diferencia':<15}")
    print("-" * 75)
    print(f"{'Log-loss':<20} {ll_base:<20.4f} {ll_mejorado:<20.4f} {ll_mejorado - ll_base:<+.4f}")
    print(f"{'Acierto 1X2':<20} {ac_base:<20.1f}% {ac_mejorado:<20.1f}% {ac_mejorado - ac_base:<+.1f} pp")
    print()

    if ll_mejorado < ll_base:
        print(f"✅ Las mejoras REDUCEN el log-loss en {ll_base - ll_mejorado:.4f} (menos es mejor)")
    else:
        print(f"⚠️  Las mejoras AUMENTAN el log-loss en {ll_mejorado - ll_base:.4f}")
    if ac_mejorado > ac_base:
        print(f"✅ Las mejoras SUBEN el acierto en {ac_mejorado - ac_base:.1f} puntos porcentuales")
    else:
        print(f"⚠️  Las mejoras BAJAN el acierto en {ac_base - ac_mejorado:.1f} pp")

    # Guardar reporte
    ruta = os.path.join(REPORTS, "impacto_mejoras.md")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("# Impacto de las variables adicionales sobre los 192 partidos históricos\n\n")
        f.write(f"Se comparó el rendimiento del modelo **sin** y **con** las variables\n")
        f.write(f"de `contexto_avanzado.json` (PIB, Gini, valor mercado, carga física,\n")
        f.write(f"experiencia, clubes) + momentum (forma reciente) sobre los 192 partidos\n")
        f.write(f"de los Mundiales 2014, 2018 y 2022.\n\n")
        f.write(f"| Métrica | Base (solo Elo) | Con mejoras | Diferencia |\n")
        f.write(f"|---|---|---|---|\n")
        f.write(f"| Log-loss | {ll_base:.4f} | {ll_mejorado:.4f} | {ll_mejorado - ll_base:+.4f} |\n")
        f.write(f"| Acierto 1X2 | {ac_base:.1f}% | {ac_mejorado:.1f}% | {ac_mejorado - ac_base:+.1f} pp |\n")
        f.write(f"\n*Nota: los datos de PIB, valor mercado, etc. son de 2024-2026 y se aplican\n")
        f.write(f"retroactivamente, lo cual es un proxy imperfecto. La validación real\n")
        f.write(f"será contra los resultados del Mundial 2026.*\n")
    print(f"\nOK -> {ruta}")


if __name__ == "__main__":
    comparar()