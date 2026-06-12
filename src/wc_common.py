# -*- coding: utf-8 -*-
"""
Motor central del simulador del Mundial 2026.

Componentes:
  1. Ratings Elo calculados sobre TODO el historial de partidos internacionales
     (1872-2026), con factor K segun importancia del torneo y multiplicador
     por margen de goles (metodologia World Football Elo).
  2. Modelo de goles: regresion de Poisson  lambda = exp(a + b * diff_elo/100)
     ajustada por maxima verosimilitud sobre partidos competitivos 2010-2026,
     con correccion Dixon-Coles (rho) para marcadores bajos/empates.
  3. Simulador de partidos (90', prorroga, penales) y de torneos completos.
"""
import csv
import math
import os
import random
from bisect import bisect_left
from collections import defaultdict

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "data")
REPORTS = os.path.join(BASE, "reports")

HOME_ELO = 80.0          # ventaja de local (puntos Elo) cuando neutral=FALSE
ELO_INICIAL = 1500.0
MAX_GOLES = 10           # tamano de la matriz de marcadores

# ---------------------------------------------------------------- datos

def cargar_partidos():
    """Lee results.csv y devuelve lista de dicts ordenada por fecha."""
    ruta = os.path.join(DATA, "results.csv")
    with open(ruta, encoding="utf-8") as f:
        filas = list(csv.DictReader(f))
    filas.sort(key=lambda r: r["date"])
    return filas


def factor_k(torneo):
    """Importancia del torneo -> factor K del Elo."""
    t = torneo.lower()
    if t == "fifa world cup":
        return 60.0
    if "qualification" in t:
        return 40.0
    if t in ("uefa euro", "copa américa", "copa america", "african cup of nations",
             "afc asian cup", "gold cup", "concacaf championship", "oceania nations cup",
             "confederations cup", "finalissima"):
        return 50.0
    if "nations league" in t:
        return 35.0
    if t == "friendly":
        return 20.0
    return 30.0


def mult_margen(dif_goles):
    """Multiplicador Elo por margen de goles (World Football Elo)."""
    d = abs(dif_goles)
    if d <= 1:
        return 1.0
    if d == 2:
        return 1.5
    return (11.0 + d) / 8.0


def esperado(ra, rb):
    return 1.0 / (1.0 + 10.0 ** (-(ra - rb) / 400.0))


def pase_elo(partidos, fechas_snapshot=(), marcar_torneos=()):
    """
    Recorre cronologicamente todos los partidos jugados y actualiza Elo.

    Devuelve:
      ratings        : dict equipo -> Elo final (al dia de hoy)
      snapshots      : dict fecha -> copia de ratings JUSTO ANTES de esa fecha
      muestras_fit   : [(goles, diff_elo_efectivo)] partidos competitivos 2010+
      partidos_fit   : [(ga, gb, diff_a)] para ajustar rho
      partidos_wc    : dict anio -> [(fila, ra_pre, rb_pre)]
      momentum       : dict equipo -> delta Elo ultimos 10 partidos (forma reciente)
      h2h_reciente   : dict (a,b) -> (pct_victorias_a, n_enfrentamientos)
    """
    ratings = defaultdict(lambda: ELO_INICIAL)
    n_jugados = defaultdict(int)
    snapshots = {}
    pendientes = sorted(fechas_snapshot)
    muestras_fit = []
    partidos_fit = []
    partidos_wc = defaultdict(list)
    # momentum: guardamos los ultimos 10 deltas Elo por equipo
    historial_deltas = defaultdict(list)

    for fila in partidos:
        if fila["home_score"] in ("NA", "", None):
            continue
        fecha = fila["date"]
        while pendientes and fecha >= pendientes[0]:
            snapshots[pendientes.pop(0)] = dict(ratings)

        a, b = fila["home_team"], fila["away_team"]
        ga, gb = int(fila["home_score"]), int(fila["away_score"])
        neutral = fila["neutral"].upper() == "TRUE"
        ra, rb = ratings[a], ratings[b]
        bono = 0.0 if neutral else HOME_ELO

        if (fecha >= "2010-01-01" and fila["tournament"].lower() != "friendly"
                and n_jugados[a] >= 30 and n_jugados[b] >= 30):
            diff_a = (ra + bono) - rb
            muestras_fit.append((ga, diff_a))
            muestras_fit.append((gb, -diff_a))
            partidos_fit.append((ga, gb, diff_a))

        if fila["tournament"] == "FIFA World Cup":
            anio = fecha[:4]
            if anio in marcar_torneos:
                partidos_wc[anio].append((fila, ra, rb))

        we = esperado(ra + bono, rb)
        if ga > gb:
            w = 1.0
        elif ga == gb:
            w = 0.5
        else:
            w = 0.0
        k = factor_k(fila["tournament"]) * mult_margen(ga - gb)
        delta = k * (w - we)
        ratings[a] = ra + delta
        ratings[b] = rb - delta
        n_jugados[a] += 1
        n_jugados[b] += 1
        # guardar deltas para momentum (ultimos 10)
        historial_deltas[a].append(delta)
        historial_deltas[b].append(-delta)
        if len(historial_deltas[a]) > 10:
            historial_deltas[a].pop(0)
        if len(historial_deltas[b]) > 10:
            historial_deltas[b].pop(0)

    for f in pendientes:
        snapshots[f] = dict(ratings)

    # calcular momentum: promedio de los ultimos 10 deltas
    momentum = {}
    for e, deltas in historial_deltas.items():
        if len(deltas) >= 3:
            momentum[e] = sum(deltas) / len(deltas)
        else:
            momentum[e] = 0.0

    return (dict(ratings), snapshots, muestras_fit, partidos_fit,
            dict(partidos_wc), momentum)


# ------------------------------------------------- modelo de goles (Poisson)

def ajustar_poisson(muestras):
    """
    MLE Newton-Raphson para  lambda_i = exp(a + b * x_i),  x = diff_elo/100.
    """
    a, b = 0.1, 0.1
    datos = [(g, d / 100.0) for g, d in muestras]
    for _ in range(50):
        ga_ = gb_ = haa = hab = hbb = 0.0
        for y, x in datos:
            mu = math.exp(a + b * x)
            r = y - mu
            ga_ += r
            gb_ += x * r
            haa -= mu
            hab -= x * mu
            hbb -= x * x * mu
        det = haa * hbb - hab * hab
        da = (gb_ * hab - ga_ * hbb) / det
        db = (ga_ * hab - gb_ * haa) / det
        a += da
        b += db
        if abs(da) < 1e-10 and abs(db) < 1e-10:
            break
    return a, b


def tau_dc(x, y, la, lb, rho):
    """Correccion Dixon-Coles para marcadores bajos."""
    if x == 0 and y == 0:
        return 1.0 - la * lb * rho
    if x == 0 and y == 1:
        return 1.0 + la * rho
    if x == 1 and y == 0:
        return 1.0 + lb * rho
    if x == 1 and y == 1:
        return 1.0 - rho
    return 1.0


def ajustar_rho(partidos_fit, a, b):
    """Busqueda en malla del rho de Dixon-Coles que maximiza la verosimilitud."""
    mejor_rho, mejor_ll = 0.0, -1e18
    pre = []
    for ga, gb, diff in partidos_fit:
        la = math.exp(a + b * diff / 100.0)
        lb = math.exp(a - b * diff / 100.0)
        pre.append((ga, gb, la, lb))
    rho = -0.20
    while rho <= 0.10 + 1e-9:
        ll = 0.0
        for ga, gb, la, lb in pre:
            t = tau_dc(ga, gb, la, lb, rho)
            if t <= 0:
                ll = -1e18
                break
            ll += math.log(t)
        if ll > mejor_ll:
            mejor_ll, mejor_rho = ll, rho
        rho += 0.01
    return round(mejor_rho, 2)


class ModeloGoles:
    """Encapsula (a, b, rho) y produce matrices de probabilidad de marcador."""

    def __init__(self, a, b, rho):
        self.a, self.b, self.rho = a, b, rho
        self._cache = {}

    def lambdas(self, elo_a, elo_b):
        d = (elo_a - elo_b) / 100.0
        return math.exp(self.a + self.b * d), math.exp(self.a - self.b * d)

    def matriz(self, la, lb):
        """Matriz P(marcador = (i,j)) con correccion DC, tamano (M+1)x(M+1)."""
        clave = (round(la, 4), round(lb, 4))
        if clave in self._cache:
            return self._cache[clave]
        pa = [math.exp(-la) * la ** i / math.factorial(i) for i in range(MAX_GOLES + 1)]
        pb = [math.exp(-lb) * lb ** j / math.factorial(j) for j in range(MAX_GOLES + 1)]
        m = [[pa[i] * pb[j] * tau_dc(i, j, la, lb, self.rho)
              for j in range(MAX_GOLES + 1)] for i in range(MAX_GOLES + 1)]
        s = sum(sum(f) for f in m)
        m = [[v / s for v in f] for f in m]
        # distribucion acumulada plana para muestreo rapido
        plana, acum, tot = [], [], 0.0
        for i in range(MAX_GOLES + 1):
            for j in range(MAX_GOLES + 1):
                tot += m[i][j]
                plana.append((i, j))
                acum.append(tot)
        res = (m, plana, acum)
        self._cache[clave] = res
        return res

    def probs_1x2(self, elo_a, elo_b):
        la, lb = self.lambdas(elo_a, elo_b)
        m, _, _ = self.matriz(la, lb)
        pw = sum(m[i][j] for i in range(MAX_GOLES + 1) for j in range(MAX_GOLES + 1) if i > j)
        pd = sum(m[i][i] for i in range(MAX_GOLES + 1))
        return pw, pd, 1.0 - pw - pd

    def marcador_mas_probable(self, elo_a, elo_b):
        la, lb = self.lambdas(elo_a, elo_b)
        m, _, _ = self.matriz(la, lb)
        mejor = max(((m[i][j], i, j) for i in range(MAX_GOLES + 1)
                     for j in range(MAX_GOLES + 1)))
        return mejor[1], mejor[2], mejor[0]

    def muestrear_90(self, elo_a, elo_b, rng):
        la, lb = self.lambdas(elo_a, elo_b)
        _, plana, acum = self.matriz(la, lb)
        return plana[bisect_left(acum, rng.random() * acum[-1])]

    def muestrear_eliminatoria(self, elo_a, elo_b, rng):
        """Devuelve (ga, gb, gano_a) resolviendo prorroga y penales."""
        ga, gb = self.muestrear_90(elo_a, elo_b, rng)
        if ga != gb:
            return ga, gb, ga > gb
        la, lb = self.lambdas(elo_a, elo_b)
        ea = _poisson(la * 0.31, rng)      # 30 min a ritmo levemente menor
        eb = _poisson(lb * 0.31, rng)
        ga, gb = ga + ea, gb + eb
        if ga != gb:
            return ga, gb, ga > gb
        # penales: casi moneda al aire con leve sesgo por calidad
        p = min(0.62, max(0.38, 0.5 + (elo_a - elo_b) / 4000.0))
        return ga, gb, rng.random() < p


def _poisson(lam, rng):
    l = math.exp(-lam)
    k, p = 0, 1.0
    while True:
        p *= rng.random()
        if p <= l:
            return k
        k += 1


# --------------------------------------------- torneo clasico de 32 (2014-22)

# estructura abstracta identica en 2014/2018/2022 (verificada partido a partido)
LLAVE_32 = {
    "octavos": [("1A", "2B"), ("1C", "2D"), ("1B", "2A"), ("1D", "2C"),
                ("1E", "2F"), ("1G", "2H"), ("1F", "2E"), ("1H", "2G")],
    "cuartos": [(0, 1), (4, 5), (2, 3), (6, 7)],   # indices de octavos
    "semis":   [(0, 1), (2, 3)],                    # indices de cuartos
}


def simular_grupo(equipos, elos, modelo, rng, ajuste=None):
    """
    Round-robin de un grupo. `ajuste(equipo, rival)` -> Elo efectivo opcional.
    Devuelve lista ordenada [(equipo, pts, dg, gf)] con desempates FIFA
    (puntos, dif. goles, goles a favor, enfrentamiento directo, azar).
    """
    pts = {e: 0 for e in equipos}
    gf = {e: 0 for e in equipos}
    gc = {e: 0 for e in equipos}
    h2h = {}
    for i in range(len(equipos)):
        for j in range(i + 1, len(equipos)):
            a, b = equipos[i], equipos[j]
            ea = ajuste(a, b) if ajuste else elos[a]
            eb = ajuste(b, a) if ajuste else elos[b]
            ga, gb = modelo.muestrear_90(ea, eb, rng)
            gf[a] += ga; gc[a] += gb; gf[b] += gb; gc[b] += ga
            if ga > gb:
                pts[a] += 3; h2h[(a, b)] = a
            elif gb > ga:
                pts[b] += 3; h2h[(a, b)] = b
            else:
                pts[a] += 1; pts[b] += 1; h2h[(a, b)] = None

    def clave(e):
        return (pts[e], gf[e] - gc[e], gf[e], rng.random())
    orden = sorted(equipos, key=clave, reverse=True)
    # enfrentamiento directo cuando dos quedan exactamente iguales
    for k in range(len(orden) - 1):
        a, b = orden[k], orden[k + 1]
        if (pts[a], gf[a] - gc[a], gf[a]) == (pts[b], gf[b] - gc[b], gf[b]):
            g = h2h.get((a, b), h2h.get((b, a)))
            if g == b:
                orden[k], orden[k + 1] = b, a
    return [(e, pts[e], gf[e] - gc[e], gf[e]) for e in orden]


def simular_mundial_32(grupos, elos, modelo, rng):
    """Simula un mundial formato 1998-2022. Devuelve dict de logros por equipo."""
    pos = {}
    for letra, eqs in grupos.items():
        tabla = simular_grupo(eqs, elos, modelo, rng)
        pos["1" + letra] = tabla[0][0]
        pos["2" + letra] = tabla[1][0]
    octavos = [(pos[x], pos[y]) for x, y in LLAVE_32["octavos"]]
    w8 = [_ko(a, b, elos, modelo, rng) for a, b in octavos]
    w4 = [_ko(w8[i], w8[j], elos, modelo, rng) for i, j in LLAVE_32["cuartos"]]
    w2 = [_ko(w4[i], w4[j], elos, modelo, rng) for i, j in LLAVE_32["semis"]]
    campeon = _ko(w2[0], w2[1], elos, modelo, rng)
    return {"octavos": [t for p in octavos for t in p], "cuartos": w8,
            "semis": w4, "final": w2, "campeon": campeon}


def _ko(a, b, elos, modelo, rng):
    _, _, gana_a = modelo.muestrear_eliminatoria(elos[a], elos[b], rng)
    return a if gana_a else b


def preparar_modelo(marcar_torneos=("2014", "2018", "2022"),
                    fechas_snapshot=("2014-06-12", "2018-06-14", "2022-11-20")):
    """Pipeline completo: Elo + ajuste del modelo de goles. Devuelve todo."""
    partidos = cargar_partidos()
    ratings, snaps, muestras, pfit, pwc, momentum = pase_elo(
        partidos, fechas_snapshot=fechas_snapshot, marcar_torneos=marcar_torneos)
    a, b = ajustar_poisson(muestras)
    rho = ajustar_rho(pfit, a, b)
    modelo = ModeloGoles(a, b, rho)
    return {
        "partidos": partidos, "ratings": ratings, "snapshots": snaps,
        "modelo": modelo, "n_muestras": len(muestras), "partidos_wc": pwc,
        "params": {"a": a, "b": b, "rho": rho},
        "momentum": momentum,
    }
