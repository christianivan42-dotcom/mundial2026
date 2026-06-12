# -*- coding: utf-8 -*-
"""
Comparador de cuotas entre VARIAS casas de apuestas reales (line shopping).

Fuente: The Odds API (https://the-odds-api.com) — agregador con cuotas reales
de decenas de casas (DraftKings, FanDuel, BetMGM, Caesars, Pinnacle, Betfair,
Bovada, Unibet, etc.). La clave gratuita da 500 consultas/mes; una consulta
trae TODOS los partidos del Mundial con TODAS las casas, asi que refrescando
cada 45-60 min sobra presupuesto.

Para activarlo: registrate gratis en the-odds-api.com, copia tu clave en
data/cartera.json -> config.odds_api_key, y reinicia el servidor.
Sin clave, el sistema sigue funcionando con DraftKings (via ESPN).

Que calcula:
  - mejor cuota disponible por resultado y en que casa esta (line shopping)
  - margen (comision implicita) de cada casa -> ranking de "mejores paginas"
  - probabilidad de consenso del mercado (mediana de-vig entre casas), mas
    robusta que la de una sola casa para detectar valor real
"""
import json
import statistics
import urllib.request

URL = ("https://api.the-odds-api.com/v4/sports/soccer_fifa_world_cup/odds/"
       "?apiKey={key}&regions=us,uk,eu&markets=h2h&oddsFormat=decimal")


def obtener(key):
    """Descarga cuotas h2h de todas las casas. Lanza excepcion si falla."""
    req = urllib.request.Request(URL.format(key=key),
                                 headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        restante = r.headers.get("x-requests-remaining")
        data = json.load(r)
    return data, restante


def consolidar(data, resolver):
    """
    data: respuesta de The Odds API. resolver: fn nombre->nombre del dataset.
    Devuelve dict par(frozenset) -> {
        home, away,
        casas:    {casa: {seleccion: cuota_decimal}},
        ofertas:  {seleccion: {cuota, casa}}          (la MEJOR de cada una)
        consenso: {seleccion: prob}                   (mediana de-vig)
    }
    """
    out = {}
    for ev in data:
        h = resolver(ev.get("home_team", ""))
        a = resolver(ev.get("away_team", ""))
        if not h or not a:
            continue
        casas = {}
        for bk in ev.get("bookmakers", []):
            for mk in bk.get("markets", []):
                if mk.get("key") != "h2h":
                    continue
                sel = {}
                for o in mk.get("outcomes", []):
                    nombre = o.get("name", "")
                    eq = resolver(nombre)
                    etiqueta = (h if eq == h else a if eq == a else
                                "Empate" if nombre.lower() == "draw" else None)
                    if etiqueta and o.get("price"):
                        sel[etiqueta] = float(o["price"])
                if len(sel) == 3:
                    casas[bk.get("title") or bk.get("key")] = sel
        if not casas:
            continue

        ofertas = {}
        for s in (h, "Empate", a):
            mejor = max(casas.items(), key=lambda kv: kv[1].get(s, 0.0))
            ofertas[s] = {"cuota": round(mejor[1][s], 3), "casa": mejor[0]}

        consenso = {}
        for s in (h, "Empate", a):
            probs = []
            for sel in casas.values():
                tot = sum(1.0 / v for v in sel.values())
                probs.append((1.0 / sel[s]) / tot)       # de-vig de esa casa
            consenso[s] = round(statistics.median(probs), 4)

        out[frozenset((h, a))] = {"home": h, "away": a, "casas": casas,
                                  "ofertas": ofertas, "consenso": consenso}
    return out


def ranking_casas(consolidado):
    """Margen promedio por casa: cuanto te cobra cada 'pagina' por apostar.
    Menor margen = mejores cuotas = mejor pagina para el apostador."""
    margenes = {}
    for m in consolidado.values():
        for casa, sel in m["casas"].items():
            margen = sum(1.0 / v for v in sel.values()) - 1.0
            margenes.setdefault(casa, []).append(margen)
    filas = [{"casa": c, "margen_pct": round(100 * statistics.mean(v), 2),
              "partidos": len(v)} for c, v in margenes.items()]
    filas.sort(key=lambda x: x["margen_pct"])
    return filas
