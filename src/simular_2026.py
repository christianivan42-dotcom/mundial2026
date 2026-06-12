# -*- coding: utf-8 -*-
"""
Paso 3: simulacion Monte Carlo del Mundial 2026 (48 equipos, 12 grupos,
ronda de 32 con los 8 mejores terceros, cuadro oficial FIFA).

Factores considerados ademas del Elo:
  - Localia real: el calendario oficial dice en que ciudad se juega cada
    partido de grupos; los anfitriones reciben bono Elo en su pais.
    Mexico recibe un bono reducido cuando juega en EE.UU. (afluencia mexicana).
  - Altitud: Ciudad de Mexico (2240 m) y Zapopan (1566 m) penalizan a
    selecciones no habituadas; Mexico/Ecuador/Colombia/Sudafrica no sufren.
  - Calor de verano: penaliza a selecciones de clima frio en estadios SIN
    techo de ciudades calurosas (Monterrey, Miami, Kansas City, Filadelfia,
    Nueva Jersey, Guadalajara). Los estadios techados (Dallas, Houston,
    Atlanta, Los Angeles, Vancouver) neutralizan el calor.
  - Lesiones / contexto (economia, politica, salud, moral): ajustes Elo por
    equipo editables en data/ajustes_2026.json. La forma reciente, crisis
    federativas, etc. ya estan capturadas implicitamente por el Elo, que se
    actualiza con cada partido hasta el 10-jun-2026.

Genera reports/predicciones_2026.md, prob_avance_2026.csv,
partidos_grupos_2026.csv
"""
import csv
import json
import os
import random
from collections import defaultdict

from wc_common import preparar_modelo, REPORTS, DATA, _poisson

# ----------------------------------------------------------- configuracion

GRUPOS_REF = {   # composicion oficial (sorteo dic-2025 + repechajes mar-2026)
    "A": {"Mexico", "South Africa", "South Korea", "Czech Republic"},
    "B": {"Canada", "Switzerland", "Qatar", "Bosnia and Herzegovina"},
    "C": {"Brazil", "Morocco", "Scotland", "Haiti"},
    "D": {"United States", "Turkey", "Australia", "Paraguay"},
    "E": {"Germany", "Ecuador", "Ivory Coast"},          # 4to: Curazao (nombre del dataset)
    "F": {"Netherlands", "Japan", "Sweden", "Tunisia"},
    "G": {"Belgium", "Iran", "Egypt", "New Zealand"},
    "H": {"Spain", "Uruguay", "Saudi Arabia", "Cape Verde"},
    "I": {"France", "Senegal", "Norway", "Iraq"},
    "J": {"Argentina", "Austria", "Algeria", "Jordan"},
    "K": {"Portugal", "Colombia", "Uzbekistan", "DR Congo"},
    "L": {"England", "Croatia", "Ghana", "Panama"},
}

SEDES = {  # ciudad -> pais, altitud (m), calor extremo al aire libre, techo
    "Mexico City":     ("Mexico", 2240, False, False),
    "Zapopan":         ("Mexico", 1566, True,  False),
    "Guadalupe":       ("Mexico",  540, True,  False),
    "Arlington":       ("United States", 180, True,  True),
    "Atlanta":         ("United States", 320, True,  True),
    "Houston":         ("United States",  15, True,  True),
    "Inglewood":       ("United States",  30, False, True),
    "Kansas City":     ("United States", 270, True,  False),
    "Philadelphia":    ("United States",  10, True,  False),
    "Foxborough":      ("United States",  70, False, False),
    "Miami Gardens":   ("United States",   3, True,  False),
    "East Rutherford": ("United States",   3, True,  False),
    "Santa Clara":     ("United States",   5, False, False),
    "Seattle":         ("United States",   5, False, False),
    "Toronto":         ("Canada",  76, False, False),
    "Vancouver":       ("Canada",   0, False, True),
}

ADAPTADOS_CALOR = {
    "Mexico", "Brazil", "Colombia", "Ecuador", "Paraguay", "Haiti", "Panama",
    "Qatar", "Saudi Arabia", "Iraq", "Jordan", "Iran", "Egypt", "Algeria",
    "Tunisia", "Morocco", "Senegal", "Ivory Coast", "Ghana", "Cape Verde",
    "DR Congo", "South Africa", "Uzbekistan", "United States", "Australia",
}
ADAPTADOS_ALTITUD = {"Mexico", "Ecuador", "Colombia", "South Africa"}
ANFITRIONES = {"Mexico", "United States", "Canada"}

# ronda de 32 oficial (T## = mejor tercero asignado a ese cruce)
R32 = [("M73", "2A", "2B"), ("M74", "1E", "T74"), ("M75", "1F", "2C"),
       ("M76", "1C", "2F"), ("M77", "1I", "T77"), ("M78", "2E", "2I"),
       ("M79", "1A", "T79"), ("M80", "1L", "T80"), ("M81", "1D", "T81"),
       ("M82", "1G", "T82"), ("M83", "2K", "2L"), ("M84", "1H", "2J"),
       ("M85", "1B", "T85"), ("M86", "1J", "2H"), ("M87", "1K", "T87"),
       ("M88", "2D", "2G")]
SLOTS_TERCEROS = {"M74": "ABCDF", "M77": "CDFGH", "M79": "CEFHI",
                  "M80": "EHIJK", "M81": "BEFIJ", "M82": "AEHIJ",
                  "M85": "EFGIJ", "M87": "DEIJL"}
R16 = [("M89", "M74", "M77"), ("M90", "M73", "M75"), ("M91", "M76", "M78"),
       ("M92", "M79", "M80"), ("M93", "M83", "M84"), ("M94", "M81", "M82"),
       ("M95", "M86", "M88"), ("M96", "M85", "M87")]
QF = [("M97", "M89", "M90"), ("M98", "M93", "M94"),
      ("M99", "M91", "M92"), ("M100", "M95", "M96")]
SF = [("M101", "M97", "M98"), ("M102", "M99", "M100")]


def cargar_ajustes():
    ruta = os.path.join(DATA, "ajustes_2026.json")
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def cargar_contexto_avanzado():
    """Lee data/contexto_avanzado.json con factores socio-economicos/deportivos."""
    ruta = os.path.join(DATA, "contexto_avanzado.json")
    if not os.path.exists(ruta):
        return {}
    with open(ruta, encoding="utf-8") as f:
        return json.load(f)


def calcular_ajuste_avanzado(equipo, ctx_avanzado, pesos):
    """Traduce factores socio-economicos/deportivos a puntos Elo."""
    if not pesos.get("activo", False) or equipo not in ctx_avanzado:
        return 0.0
    d = ctx_avanzado[equipo]
    ajuste = 0.0
    # PIB per capita: normalizado logaritmicamente (media ~25000, max ~94000)
    pib = d.get("pib_per_capita", 15000)
    pib_norm = (min(pib, 100000) - 15000) / 35000  # rango ~[-0.4, 2.4]
    ajuste += pesos.get("peso_pib", 0) * pib_norm
    # Gini (desigualdad): mas desigual = peor cohesion
    gini = d.get("gini", 0.35)
    gini_norm = (gini - 0.30) / 0.20  # centrado en 0.30
    ajuste += pesos.get("peso_gini", 0) * gini_norm
    # Valor de mercado (millones USD): proxy de calidad de plantel
    valor = d.get("valor_mercado_mill", 100)
    valor_norm = (min(valor, 1200) - 100) / 500  # rango ~[-0.2, 2.2]
    ajuste += pesos.get("peso_valor_mercado", 0) * valor_norm
    # Carga fisica: >3000 min sobrecarga, <2600 fresco
    minutos = d.get("minutos_promedio", 2800)
    ajuste += pesos.get("peso_fisico", 0) * (3000 - minutos) / 100
    # Experiencia en Mundiales: mas partidos = mejor en KO
    exp = d.get("experiencia_mundiales", 10)
    ajuste += pesos.get("peso_experiencia", 0) * (exp - 15) / 10
    # Coeficiente de clubes: calidad de las ligas donde juegan
    coef = d.get("coef_clubes", 50)
    ajuste += pesos.get("peso_clubes", 0) * (coef - 50) / 10
    return round(ajuste, 1)


def cargar_calendario(partidos):
    """Extrae los 72 partidos de grupos del calendario oficial del dataset.
    Si un partido ya se jugo, guarda su resultado real en `_real`."""
    fix = [r for r in partidos
           if r["tournament"] == "FIFA World Cup"
           and "2026-06-11" <= r["date"] <= "2026-06-27"]
    assert len(fix) == 72, f"esperaba 72 partidos de grupos, hay {len(fix)}"
    for r in fix:
        if r["home_score"] not in ("NA", "", None):
            r["_real"] = (int(r["home_score"]), int(r["away_score"]))
    return fix


def asignar_grupos(fixtures):
    """Reconstruye los 12 grupos desde el calendario y les pone su letra."""
    vecinos = defaultdict(set)
    for r in fixtures:
        vecinos[r["home_team"]].add(r["away_team"])
        vecinos[r["away_team"]].add(r["home_team"])
    vistos, comps = set(), []
    for t in vecinos:
        if t in vistos:
            continue
        comp, pila = set(), [t]
        while pila:
            u = pila.pop()
            if u in comp:
                continue
            comp.add(u)
            pila.extend(vecinos[u] - comp)
        vistos |= comp
        comps.append(comp)
    assert len(comps) == 12 and all(len(c) == 4 for c in comps)
    grupos = {}
    for comp in comps:
        letra = max(GRUPOS_REF, key=lambda L: len(GRUPOS_REF[L] & comp))
        assert len(GRUPOS_REF[letra] & comp) >= 3, f"grupo no identificado: {comp}"
        grupos[letra] = sorted(comp)
    assert len(grupos) == 12
    return grupos


def elo_efectivo(equipo, ciudad, base, prm):
    """Elo del equipo ajustado por sede (localia, altitud, calor)."""
    elo = base[equipo]
    pais, alt, calor, techo = SEDES[ciudad]
    if equipo in ANFITRIONES and equipo == pais:
        elo += prm["bono_local"]
    elif equipo == "Mexico" and pais == "United States":
        elo += prm["bono_mexico_en_eua"]
    if alt >= 1400 and equipo not in ADAPTADOS_ALTITUD:
        elo -= prm["penal_altitud"]
    if calor and not techo and equipo not in ADAPTADOS_CALOR:
        elo -= prm["penal_calor"]
    return elo


def ordenar_tabla(equipos, pts, dif, gf, h2h, rng):
    def clave(e):
        return (pts[e], dif[e], gf[e], rng.random())
    orden = sorted(equipos, key=clave, reverse=True)
    for k in range(len(orden) - 1):
        a, b = orden[k], orden[k + 1]
        if (pts[a], dif[a], gf[a]) == (pts[b], dif[b], gf[b]):
            if h2h.get((a, b), h2h.get((b, a))) == b:
                orden[k], orden[k + 1] = b, a
    return orden


def asignar_terceros(califican, rng):
    """Asigna los 8 terceros (letras de grupo) a los cruces oficiales.
    Backtracking sobre la tabla de combinaciones FIFA."""
    slots = sorted(SLOTS_TERCEROS, key=lambda s: len(set(SLOTS_TERCEROS[s]) & califican))
    asig = {}

    def bt(i, libres):
        if i == len(slots):
            return True
        s = slots[i]
        opciones = [L for L in SLOTS_TERCEROS[s] if L in libres]
        rng.shuffle(opciones)
        for L in opciones:
            asig[s] = L
            if bt(i + 1, libres - {L}):
                return True
            del asig[s]
        return False

    if not bt(0, set(califican)):    # combinacion sin solucion exacta (rarisimo)
        restantes = list(califican)
        rng.shuffle(restantes)
        for s in SLOTS_TERCEROS:
            if s not in asig:
                asig[s] = restantes.pop()
    return asig


def simular_torneo(fixtures_por_grupo, base, modelo, prm, rng, ko_reales=None):
    """Una simulacion del torneo. Respeta resultados reales (`_real`), partidos
    en vivo (`_vivo` = marcador actual + minuto, se simula solo el resto) y
    eliminatorias ya jugadas (`ko_reales`: frozenset(equipos) -> ganador)."""
    pos = {}
    terceros = []
    for letra, partidos in fixtures_por_grupo.items():
        equipos = sorted({t for p in partidos for t in (p["home_team"], p["away_team"])})
        pts = {e: 0 for e in equipos}
        dif = {e: 0 for e in equipos}
        gf = {e: 0 for e in equipos}
        h2h = {}
        for p in partidos:
            a, b = p["home_team"], p["away_team"]
            if "_real" in p:
                ga, gb = p["_real"]
            elif "_vivo" in p:
                g0a, g0b, minuto = p["_vivo"]
                resto = max(0.0, (90.0 - minuto) / 90.0)
                la, lb = modelo.lambdas(p["_ea"], p["_eb"])
                ga = g0a + _poisson(la * resto, rng)
                gb = g0b + _poisson(lb * resto, rng)
            else:
                ga, gb = modelo.muestrear_90(p["_ea"], p["_eb"], rng)
            dif[a] += ga - gb; dif[b] += gb - ga; gf[a] += ga; gf[b] += gb
            if ga > gb:
                pts[a] += 3; h2h[(a, b)] = a
            elif gb > ga:
                pts[b] += 3; h2h[(a, b)] = b
            else:
                pts[a] += 1; pts[b] += 1; h2h[(a, b)] = None
        orden = ordenar_tabla(equipos, pts, dif, gf, h2h, rng)
        pos["1" + letra] = orden[0]
        pos["2" + letra] = orden[1]
        t = orden[2]
        terceros.append((letra, t, pts[t], dif[t], gf[t]))

    terceros.sort(key=lambda x: (x[2], x[3], x[4], rng.random()), reverse=True)
    californ = {x[0] for x in terceros[:8]}
    eq_tercero = {x[0]: x[1] for x in terceros[:8]}
    asig = asignar_terceros(californ, rng)
    for slot, letra in asig.items():
        pos["T" + slot[1:]] = eq_tercero[letra]

    def elo_ko(e):
        elo = base[e] + (prm["bono_local"] * prm["factor_local_ko"]
                         if e in ANFITRIONES else 0.0)
        return elo

    def resolver(a, b):
        if ko_reales:
            w = ko_reales.get(frozenset((a, b)))
            if w is not None:
                return w
        _, _, gana_a = modelo.muestrear_eliminatoria(elo_ko(a), elo_ko(b), rng)
        return a if gana_a else b

    ganadores = {}
    cruces = {}                      # mid -> (equipoA, equipoB) de esta simulacion
    for ronda in (R32, R16, QF, SF):
        for mid, ka, kb in ronda:
            a = pos[ka] if ka in pos else ganadores[ka]
            b = pos[kb] if kb in pos else ganadores[kb]
            cruces[mid] = (a, b)
            ganadores[mid] = resolver(a, b)
    a, b = ganadores["M101"], ganadores["M102"]
    cruces["M104"] = (a, b)
    campeon = resolver(a, b)
    ganadores["M104"] = campeon

    r32_in = {pos[k] for _, ka, kb in [(m, x, y) for m, x, y in R32] for k in (ka, kb)}
    return pos, ganadores, campeon, r32_in, cruces


def main(ctx=None):
    os.makedirs(REPORTS, exist_ok=True)
    if ctx is None:
        ctx = preparar_modelo()
    modelo = ctx["modelo"]
    ajustes = cargar_ajustes()
    prm = ajustes["parametros"]
    extra = {**ajustes.get("contexto_elo", {})}
    for k, v in ajustes.get("lesiones_elo", {}).items():
        extra[k] = extra.get(k, 0) + v

    fixtures = cargar_calendario(ctx["partidos"])
    grupos = asignar_grupos(fixtures)
    equipo_grupo = {e: L for L, eqs in grupos.items() for e in eqs}

    # contexto avanzado (economia, valor mercado, fisico, experiencia, clubes)
    ctx_avanzado = cargar_contexto_avanzado()
    pesos_avanzado = ajustes.get("contexto_avanzado_pesos", {})
    momentum_factor = ajustes.get("momentum_factor", 0.0)
    momentum = ctx.get("momentum", {})
    base = {}
    for e in {t for r in fixtures for t in (r["home_team"], r["away_team"])}:
        base[e] = (ctx["ratings"][e] + extra.get(e, 0.0)
                   + calcular_ajuste_avanzado(e, ctx_avanzado, pesos_avanzado)
                   + momentum_factor * momentum.get(e, 0.0))

    # Elo efectivo por partido de grupos (sede conocida -> factores reales)
    fixtures_por_grupo = defaultdict(list)
    for p in fixtures:
        p["_ea"] = elo_efectivo(p["home_team"], p["city"], base, prm)
        p["_eb"] = elo_efectivo(p["away_team"], p["city"], base, prm)
        fixtures_por_grupo[equipo_grupo[p["home_team"]]].append(p)

    # ------------------------------------------------ Monte Carlo
    n = int(prm["iteraciones"])
    rng = random.Random(int(prm["semilla"]))
    stats = defaultdict(lambda: defaultdict(int))
    for _ in range(n):
        pos, ganadores, campeon, r32_in, _ = simular_torneo(
            fixtures_por_grupo, base, modelo, prm, rng)
        for L in grupos:
            stats[pos["1" + L]]["gana_grupo"] += 1
        for e in r32_in:
            stats[e]["r32"] += 1
        for mid, _, _ in R32:
            stats[ganadores[mid]]["r16"] += 1
        for mid, _, _ in R16:
            stats[ganadores[mid]]["cuartos"] += 1
        for mid, _, _ in QF:
            stats[ganadores[mid]]["semis"] += 1
        for mid, _, _ in SF:
            stats[ganadores[mid]]["final"] += 1
        stats[campeon]["campeon"] += 1

    # ------------------------------------------------ salidas
    filas = []
    for e in sorted(base, key=lambda x: -stats[x]["campeon"]):
        s = stats[e]
        filas.append({
            "equipo": e, "grupo": equipo_grupo[e], "elo": round(base[e]),
            "p_r32": s["r32"] / n, "p_r16": s["r16"] / n,
            "p_cuartos": s["cuartos"] / n, "p_semis": s["semis"] / n,
            "p_final": s["final"] / n, "p_campeon": s["campeon"] / n,
            "p_gana_grupo": s["gana_grupo"] / n,
        })

    with open(os.path.join(REPORTS, "prob_avance_2026.csv"), "w",
              encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(filas[0].keys()))
        w.writeheader()
        w.writerows(filas)

    # predicciones analiticas partido a partido (fase de grupos)
    con_pred = []
    for p in sorted(fixtures, key=lambda r: r["date"]):
        pw, pd, pl = modelo.probs_1x2(p["_ea"], p["_eb"])
        i, j, pm = modelo.marcador_mas_probable(p["_ea"], p["_eb"])
        con_pred.append({
            "fecha": p["date"], "grupo": equipo_grupo[p["home_team"]],
            "ciudad": p["city"], "local": p["home_team"], "visita": p["away_team"],
            "p_gana_local": round(pw, 3), "p_empate": round(pd, 3),
            "p_gana_visita": round(pl, 3),
            "marcador_mas_probable": f"{i}-{j}", "prob_marcador": round(pm, 3),
        })
    with open(os.path.join(REPORTS, "partidos_grupos_2026.csv"), "w",
              encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(con_pred[0].keys()))
        w.writeheader()
        w.writerows(con_pred)

    # reporte markdown
    L = ["# Predicciones Mundial 2026 (simulación Monte Carlo)", "",
         f"- Simulaciones del torneo completo: **{n:,}** (semilla {prm['semilla']})",
         "- Ratings al **10-jun-2026** (último partido real en los datos), "
         "ajustados por sede (localía, altitud, calor) y por las bajas del "
         "archivo `data/ajustes_2026.json`.", "",
         "## Probabilidades de campeón (top 15)", "",
         "| # | Selección | Grupo | Elo | Campeón | Final | Semis | Cuartos |",
         "|---|---|---|---|---|---|---|---|"]
    for i, f_ in enumerate(filas[:15], 1):
        L.append(f"| {i} | {f_['equipo']} | {f_['grupo']} | {f_['elo']} | "
                 f"{f_['p_campeon']:.1%} | {f_['p_final']:.1%} | "
                 f"{f_['p_semis']:.1%} | {f_['p_cuartos']:.1%} |")

    L += ["", "## Avance por equipo (los 48)", "",
          "| Selección | Grupo | Elo | Gana grupo | Pasa a R32 | R16 | Cuartos | Semis | Final | Campeón |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for f_ in sorted(filas, key=lambda x: (x["grupo"], -x["p_campeon"])):
        L.append(f"| {f_['equipo']} | {f_['grupo']} | {f_['elo']} | "
                 f"{f_['p_gana_grupo']:.0%} | {f_['p_r32']:.0%} | {f_['p_r16']:.0%} | "
                 f"{f_['p_cuartos']:.0%} | {f_['p_semis']:.0%} | "
                 f"{f_['p_final']:.0%} | {f_['p_campeon']:.1%} |")

    L += ["", "## Pronóstico partido a partido — fase de grupos", ""]
    for letra in sorted(grupos):
        L.append(f"### Grupo {letra}")
        L.append("")
        L.append("| Fecha | Partido | Ciudad | 1 | X | 2 | Marcador más probable |")
        L.append("|---|---|---|---|---|---|---|")
        for c in [c for c in con_pred if c["grupo"] == letra]:
            L.append(f"| {c['fecha']} | {c['local']} vs {c['visita']} | {c['ciudad']} | "
                     f"{c['p_gana_local']:.0%} | {c['p_empate']:.0%} | "
                     f"{c['p_gana_visita']:.0%} | {c['marcador_mas_probable']} |")
        L.append("")

    ruta = os.path.join(REPORTS, "predicciones_2026.md")
    with open(ruta, "w", encoding="utf-8") as f:
        f.write("\n".join(L))
    print(f"OK -> {ruta}")
    for f_ in filas[:8]:
        print(f"  {f_['equipo']:<15} campeon={f_['p_campeon']:.1%} final={f_['p_final']:.1%}")
    return filas


if __name__ == "__main__":
    main()
