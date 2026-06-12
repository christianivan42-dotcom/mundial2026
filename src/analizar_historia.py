# -*- coding: utf-8 -*-
"""
Paso 1: estudio partido a partido de los Mundiales 2014, 2018 y 2022.

Genera reports/analisis_historico.md con:
  - estadisticas descriptivas de cada edicion (goles, empates, sorpresas)
  - rendimiento del favorito segun brecha de Elo (la base empirica del modelo)
  - calibracion: probabilidad pronosticada vs frecuencia real observada
"""
import os
from collections import defaultdict

from wc_common import preparar_modelo, REPORTS, esperado
import math


def analizar():
    os.makedirs(REPORTS, exist_ok=True)
    ctx = preparar_modelo()
    modelo = ctx["modelo"]
    pwc = ctx["partidos_wc"]

    lineas = ["# Análisis histórico: Mundiales 2014, 2018 y 2022", ""]
    lineas.append("Se estudiaron **los 64 partidos de cada edición** (192 en total), "
                  "usando el rating Elo de cada selección *en la víspera de cada partido* "
                  "(calculado sobre ~49.000 partidos internacionales desde 1872).")
    lineas.append("")

    todas_brechas = []   # (brecha_elo, gano_favorito, empato)
    log_loss_total, n_total, aciertos = 0.0, 0, 0
    calib = defaultdict(lambda: [0, 0])   # bucket prob favorita -> [n, aciertos]

    for anio in ("2014", "2018", "2022"):
        partidos = pwc[anio]
        goles = empates = sorpresas = 0
        marcadores = defaultdict(int)
        for fila, ra, rb in partidos:
            ga, gb = int(fila["home_score"]), int(fila["away_score"])
            goles += ga + gb
            marcadores[(max(ga, gb), min(ga, gb))] += 1
            if ga == gb:
                empates += 1
            brecha = abs(ra - rb)
            fav_gano = (ga > gb and ra > rb) or (gb > ga and rb > ra)
            if brecha > 100 and not fav_gano and ga != gb:
                sorpresas += 1
            todas_brechas.append((brecha, fav_gano, ga == gb))

            # validacion probabilistica partido a partido (Elo pre-partido)
            pw, pd, pl = modelo.probs_1x2(ra, rb)
            real = 0 if ga > gb else (1 if ga == gb else 2)
            p_real = max((pw, pd, pl)[real], 1e-12)
            log_loss_total += -math.log(p_real)
            n_total += 1
            pred = max(range(3), key=lambda i: (pw, pd, pl)[i])
            if pred == real:
                aciertos += 1
            pfav = max(pw, pl)
            bucket = min(int(pfav * 10) / 10.0, 0.8)
            gano_fav_o = (real == 0 and pw >= pl) or (real == 2 and pl > pw)
            calib[bucket][0] += 1
            calib[bucket][1] += 1 if gano_fav_o else 0

        n = len(partidos)
        top3 = sorted(marcadores.items(), key=lambda kv: -kv[1])[:3]
        lineas += [
            f"## Mundial {anio}",
            "",
            f"- Partidos analizados: **{n}**",
            f"- Goles: **{goles}** ({goles / n:.2f} por partido)",
            f"- Empates en 90': **{empates}** ({100 * empates / n:.0f} %)",
            f"- Sorpresas (perdió un favorito con +100 Elo de ventaja): **{sorpresas}**",
            f"- Marcadores más comunes: " + ", ".join(
                f"{a}-{b} ({c} veces)" for (a, b), c in top3),
            "",
        ]

    # rendimiento del favorito por brecha de Elo
    lineas += ["## ¿Cuánto pesa la diferencia de calidad? (los 192 partidos)", "",
               "| Brecha Elo | Partidos | Ganó favorito | Empate | Ganó débil |",
               "|---|---|---|---|---|"]
    rangos = [(0, 50), (50, 100), (100, 200), (200, 1000)]
    for lo, hi in rangos:
        sel = [t for t in todas_brechas if lo <= t[0] < hi]
        if not sel:
            continue
        nf = sum(1 for t in sel if t[1])
        ne = sum(1 for t in sel if t[2])
        nn = len(sel)
        lineas.append(f"| {lo}–{hi if hi < 1000 else '+'} | {nn} | "
                      f"{100 * nf / nn:.0f} % | {100 * ne / nn:.0f} % | "
                      f"{100 * (nn - nf - ne) / nn:.0f} % |")
    lineas.append("")

    # validacion partido a partido
    lineas += [
        "## Validación del modelo sobre esos 192 partidos",
        "",
        f"- **Log-loss** del modelo: **{log_loss_total / n_total:.4f}** "
        f"(referencia azar puro = {math.log(3):.4f}; menor es mejor)",
        f"- Acierto del resultado 1X2: **{100 * aciertos / n_total:.1f} %** "
        "(el azar acierta 33 %)",
        "",
        "### Calibración (¿las probabilidades significan lo que dicen?)",
        "",
        "| Prob. pronosticada al favorito | Partidos | Frecuencia real |",
        "|---|---|---|",
    ]
    for bucket in sorted(calib):
        nn, ok = calib[bucket]
        lineas.append(f"| {bucket:.0%}–{bucket + 0.1:.0%} | {nn} | {ok / nn:.0%} |")

    p = ctx["params"]
    lineas += [
        "",
        "## Parámetros ajustados del modelo",
        "",
        f"- Muestras de entrenamiento (partidos competitivos 2010–2026): "
        f"**{ctx['n_muestras'] // 2} partidos**",
        f"- Poisson: `λ = exp({p['a']:.4f} + {p['b']:.4f}·Δelo/100)` "
        "(goles esperados de un equipo según su ventaja de rating)",
        f"- Corrección Dixon-Coles: `ρ = {p['rho']:.2f}` "
        "(ajusta la probabilidad de marcadores 0-0, 1-0, 0-1 y 1-1)",
        "",
    ]

    ruta = os.path.join(REPORTS, "analisis_historico.md")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(lineas))
    print(f"OK -> {ruta}")
    print(f"  log-loss={log_loss_total / n_total:.4f}  acierto={100 * aciertos / n_total:.1f}%  "
          f"a={p['a']:.4f} b={p['b']:.4f} rho={p['rho']}")
    return ctx


if __name__ == "__main__":
    analizar()
