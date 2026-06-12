# -*- coding: utf-8 -*-
"""
Motor en TIEMPO REAL del predictor.

Fuentes que consulta:
  - data/results.csv (github martj42): resultados finales confirmados;
    al refrescarse, el Elo de cada seleccion se recalcula con lo ya jugado.
  - API publico de ESPN: marcador y minuto EN VIVO de los partidos del dia.

Con eso, cada simulacion Monte Carlo queda condicionada a la realidad:
  - partido terminado  -> se usa el resultado real
  - partido en curso   -> se parte del marcador actual y se simula SOLO
                          el tiempo restante (Poisson proporcional al reloj)
  - partido futuro     -> se simula completo
  - eliminatoria jugada-> se respeta el ganador real (incluidos penales)
"""
import json
import math
import os
import time
import unicodedata
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone

import random

from wc_common import (preparar_modelo, pase_elo, cargar_partidos,
                       _poisson, mult_margen, esperado, DATA, REPORTS, MAX_GOLES)
from simular_2026 import (cargar_ajustes, cargar_calendario, asignar_grupos,
                          elo_efectivo, simular_torneo, ANFITRIONES,
                          R32, R16, QF, SF, SLOTS_TERCEROS,
                          cargar_contexto_avanzado, calcular_ajuste_avanzado)

URL_RESULTS = ("https://raw.githubusercontent.com/martj42/"
               "international_results/master/results.csv")
URL_SHOOTOUTS = ("https://raw.githubusercontent.com/martj42/"
                 "international_results/master/shootouts.csv")
URL_ESPN = ("https://site.api.espn.com/apis/site/v2/sports/"
            "soccer/fifa.world/scoreboard")

ALIAS = {  # nombre ESPN (normalizado) -> nombre del dataset
    "czechia": "Czech Republic", "czechrepublic": "Czech Republic",
    "turkiye": "Turkey", "korearepublic": "South Korea",
    "cotedivoire": "Ivory Coast", "capeverdeislands": "Cape Verde",
    "caboverde": "Cape Verde", "bosniaherzegovina": "Bosnia and Herzegovina",
    "democraticrepublicofthecongo": "DR Congo", "congodr": "DR Congo",
    "drcongo": "DR Congo", "usa": "United States", "iriran": "Iran",
}


def _norm(nombre):
    s = unicodedata.normalize("NFKD", nombre)
    return "".join(c for c in s if c.isalnum()).lower()


def _http_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.load(r)


def _descargar(url, destino):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        datos = r.read()
    if len(datos) < 100000 and url == URL_RESULTS:
        raise IOError("descarga sospechosamente pequena")
    tmp = destino + ".tmp"
    with open(tmp, "wb") as f:
        f.write(datos)
    os.replace(tmp, destino)


class EstadoTorneo:
    """Estado vivo del torneo + simulador condicionado."""

    def __init__(self, verbose=True):
        if verbose:
            print("Cargando historial y ajustando modelo (una sola vez)...")
        self.ctx = preparar_modelo()
        self.modelo = self.ctx["modelo"]
        ajustes = cargar_ajustes()
        self.prm = ajustes["parametros"]
        self.extra = dict(ajustes.get("contexto_elo", {}))
        for k, v in ajustes.get("lesiones_elo", {}).items():
            self.extra[k] = self.extra.get(k, 0) + v
        self.en_vivo = []          # eventos ESPN del dia (para mostrar)
        self.espn_ok = None
        # --- retroalimentacion autonoma ---
        self.finales_espn = {}      # par -> (local_espn, visita_espn, gl, gv)
        self.ko_espn_ganadores = {}
        self.ultimo_fit = time.time()
        self._bitacora = os.path.join(REPORTS, "bitacora_evaluacion.csv")
        self._registrados = set()
        self._eval = {"n": 0, "ll": 0.0, "ok": 0}
        self._cargar_bitacora()
        # contexto avanzado (economia, valor mercado, fisico, experiencia, clubes)
        self.ctx_avanzado = cargar_contexto_avanzado()
        self.pesos_avanzado = ajustes.get("contexto_avanzado_pesos", {})
        self._construir(self.ctx["partidos"], self.ctx["ratings"])

    # ------------------------------------------------------- construccion

    def _construir(self, partidos, ratings):
        self.ratings_csv = ratings
        fixtures = cargar_calendario(partidos)
        self.grupos = asignar_grupos(fixtures)
        self.equipo_grupo = {e: L for L, eqs in self.grupos.items() for e in eqs}
        self._idx_norm = {_norm(e): e for e in self.equipo_grupo}
        self.fixtures = sorted(fixtures, key=lambda r: r["date"])
        self.fpg = defaultdict(list)
        for p in self.fixtures:
            if "_real" in p:
                p["_fuente"] = "csv"     # ya confirmado en el dataset (Elo lo vio)
            self.fpg[self.equipo_grupo[p["home_team"]]].append(p)
        self._pares_grupo = {frozenset((p["home_team"], p["away_team"])): p
                             for p in self.fixtures}
        self.ko_reales = {}
        self.ko_info = {}
        self._ko_desde_csv(partidos)
        self.ko_reales.update(self.ko_espn_ganadores)
        # finales vistos por ESPN que el CSV aun no trae: reinyectar
        for par, (eh, ea, gh, ga) in self.finales_espn.items():
            p = self._pares_grupo.get(par)
            if p is not None and "_real" not in p:
                inv = p["home_team"] != eh
                p["_real"] = (ga, gh) if inv else (gh, ga)
                p["_fuente"] = "espn"
        self.ajustes_espn = {}
        self._absorbidos = set()
        self._recalcular_elos()
        self._absorber_finales()
        # bitacora para partidos que llegaron ya jugados via CSV
        for p in self.fixtures:
            if p.get("_fuente") == "csv":
                self._registrar_bitacora(p["date"], p["home_team"], p["away_team"],
                                         p["_real"], p["_ea"], p["_eb"], "csv")

    def _recalcular_elos(self):
        """base = Elo del CSV + lesiones/contexto + contexto avanzado + goles absorbidos via ESPN."""
        self.base = {}
        for e in self.equipo_grupo:
            self.base[e] = (self.ratings_csv[e] + self.extra.get(e, 0.0)
                           + self.ajustes_espn.get(e, 0.0)
                           + calcular_ajuste_avanzado(e, self.ctx_avanzado, self.pesos_avanzado))
        for p in self.fixtures:
            p["_ea"] = elo_efectivo(p["home_team"], p["city"], self.base, self.prm)
            p["_eb"] = elo_efectivo(p["away_team"], p["city"], self.base, self.prm)

    def _absorber_finales(self):
        """Actualiza el Elo con los finales que ESPN reporto y el CSV aun no
        trae (K=60, margen de goles). Cuando el CSV los incluya, estos deltas
        se descartan y el pase completo de Elo los recalcula (sin doble conteo)."""
        csv_ya = {par for par, p in self._pares_grupo.items()
                  if p.get("_fuente") == "csv"}
        csv_ya |= {par for par, i in self.ko_info.items()
                   if i.get("estado") == "final"}
        cambio = False
        for par, (eh, ea, gh, ga) in self.finales_espn.items():
            if par in self._absorbidos or par in csv_ya:
                continue
            es_grupo = par in self._pares_grupo
            if es_grupo:
                p = self._pares_grupo[par]
                self._registrar_bitacora(p["date"], p["home_team"], p["away_team"],
                                         p["_real"], p["_ea"], p["_eb"], "espn")
            else:
                bono = self.prm["bono_local"] * self.prm["factor_local_ko"]
                e1 = self.base[eh] + (bono if eh in ANFITRIONES else 0)
                e2 = self.base[ea] + (bono if ea in ANFITRIONES else 0)
                self._registrar_bitacora(None, eh, ea, (gh, ga), e1, e2, "espn-ko")
            ra = self.ratings_csv[eh] + self.ajustes_espn.get(eh, 0.0)
            rb = self.ratings_csv[ea] + self.ajustes_espn.get(ea, 0.0)
            w = 1.0 if gh > ga else (0.5 if gh == ga else 0.0)
            delta = 60.0 * mult_margen(gh - ga) * (w - esperado(ra, rb))
            self.ajustes_espn[eh] = self.ajustes_espn.get(eh, 0.0) + delta
            self.ajustes_espn[ea] = self.ajustes_espn.get(ea, 0.0) - delta
            self._absorbidos.add(par)
            cambio = True
        if cambio:
            self._recalcular_elos()
        return cambio

    def _ko_desde_csv(self, partidos):
        penales = {}
        ruta = os.path.join(DATA, "shootouts.csv")
        if os.path.exists(ruta):
            import csv as _csv
            with open(ruta, encoding="utf-8") as f:
                for r in _csv.DictReader(f):
                    if r["date"] >= "2026-06-28":
                        penales[frozenset((r["home_team"], r["away_team"]))] = r["winner"]
        for r in partidos:
            if (r["tournament"] == "FIFA World Cup" and r["date"] >= "2026-06-28"
                    and r["home_score"] not in ("NA", "", None)):
                a, b = r["home_team"], r["away_team"]
                ga, gb = int(r["home_score"]), int(r["away_score"])
                par = frozenset((a, b))
                w = a if ga > gb else (b if gb > ga else penales.get(par))
                if w:
                    self.ko_reales[par] = w
                self.ko_info[par] = {"fecha": r["date"], "local": a, "visita": b,
                                     "marcador": f"{ga}-{gb}", "estado": "final",
                                     "minuto": None, "ganador": w}

    # ------------------------------------------------- autoevaluacion

    def _cargar_bitacora(self):
        if not os.path.exists(self._bitacora):
            return
        import csv as _csv
        with open(self._bitacora, encoding="utf-8") as f:
            for r in _csv.DictReader(f):
                self._registrados.add((r["local"], r["visita"]))
                self._eval["n"] += 1
                self._eval["ll"] += float(r["log_loss"])
                self._eval["ok"] += int(r["acierto"])

    def _registrar_bitacora(self, fecha, local, visita, marcador, ea, eb, fuente):
        """Anota pronostico pre-partido vs resultado real (el modelo se mide
        a si mismo durante el torneo)."""
        if (local, visita) in self._registrados:
            return
        g1, g2 = marcador
        p1, px, p2 = self.modelo.probs_1x2(ea, eb)
        real = 0 if g1 > g2 else (1 if g1 == g2 else 2)
        p_real = max((p1, px, p2)[real], 1e-12)
        ll = -math.log(p_real)
        fav = max(range(3), key=lambda i: (p1, px, p2)[i])
        nuevo = not os.path.exists(self._bitacora)
        os.makedirs(REPORTS, exist_ok=True)
        with open(self._bitacora, "a", encoding="utf-8", newline="") as f:
            if nuevo:
                f.write("fecha,local,visita,marcador,p1,px,p2,"
                        "resultado,p_asignada,log_loss,acierto,fuente\n")
            f.write(f"{fecha or ''},{local},{visita},{g1}-{g2},"
                    f"{p1:.3f},{px:.3f},{p2:.3f},{'1X2'[real]},"
                    f"{p_real:.3f},{ll:.4f},{1 if fav == real else 0},{fuente}\n")
        self._registrados.add((local, visita))
        self._eval["n"] += 1
        self._eval["ll"] += ll
        self._eval["ok"] += 1 if fav == real else 0

    # ------------------------------------------------------- fuentes vivas

    def refrescar_csv(self):
        """Re-descarga resultados confirmados y recalcula el Elo con ellos."""
        try:
            _descargar(URL_RESULTS, os.path.join(DATA, "results.csv"))
            try:
                _descargar(URL_SHOOTOUTS, os.path.join(DATA, "shootouts.csv"))
            except Exception:
                pass
            if time.time() - self.ultimo_fit > 86400:
                # re-ajuste diario: vuelve a estimar (a, b, rho) con TODOS los
                # datos nuevos, no solo el Elo
                self.ctx = preparar_modelo()
                self.modelo = self.ctx["modelo"]
                self.ultimo_fit = time.time()
                p = self.ctx["params"]
                print(f"  [fit] parametros re-ajustados: a={p['a']:.4f} "
                      f"b={p['b']:.4f} rho={p['rho']}")
                self._construir(self.ctx["partidos"], self.ctx["ratings"])
            else:
                partidos = cargar_partidos()
                ratings, _, _, _, _, _ = pase_elo(partidos)
                self._construir(partidos, ratings)
            return True
        except Exception as e:
            print("  [csv] sin actualizacion:", e)
            return False

    def _resolver(self, nombre_espn):
        n = _norm(nombre_espn)
        if n in ALIAS:
            return ALIAS[n]
        return self._idx_norm.get(n)

    def aplicar_espn(self):
        """Consulta el marcador en vivo y lo inyecta en los fixtures."""
        try:
            data = _http_json(URL_ESPN)
            self.espn_ok = time.time()
        except Exception as e:
            print("  [espn] sin conexion:", e)
            return
        vivos = []
        for ev in data.get("events", []):
            try:
                comp = ev["competitions"][0]
                lados = {c["homeAway"]: c for c in comp["competitors"]}
                h, a = lados["home"], lados["away"]
                eh = self._resolver(h["team"]["displayName"])
                ea = self._resolver(a["team"]["displayName"])
                if not eh or not ea:
                    continue
                st = ev["status"]
                estado = st["type"]["state"]          # pre | in | post
                gh = int(h.get("score") or 0)
                ga = int(a.get("score") or 0)
                minuto = self._minuto(st)
                par = frozenset((eh, ea))
                info = {"fecha": ev.get("date", "")[:10], "hora_utc": ev.get("date"),
                        "local": eh, "visita": ea, "estado": estado,
                        "marcador": f"{gh}-{ga}" if estado != "pre" else None,
                        "minuto": minuto if estado == "in" else None}
                vivos.append(info)
                if par in self._pares_grupo:           # fase de grupos
                    p = self._pares_grupo[par]
                    invertido = p["home_team"] != eh
                    g1, g2 = (ga, gh) if invertido else (gh, ga)
                    if estado == "post":
                        if "_real" not in p:
                            p["_real"] = (g1, g2)
                            p["_fuente"] = "espn"
                        p.pop("_vivo", None)
                        self.finales_espn[par] = (eh, ea, gh, ga)
                    elif estado == "in":
                        # guardar prediccion original al entrar en vivo
                        if "_vivo" not in p:
                            pw, pd, pl = self.modelo.probs_1x2(p["_ea"], p["_eb"])
                            i, j, _ = self.modelo.marcador_mas_probable(p["_ea"], p["_eb"])
                            p["_pre_p1"] = pw
                            p["_pre_px"] = pd
                            p["_pre_p2"] = pl
                            p["_pre_marcador_prob"] = f"{i}-{j}"
                        p["_vivo"] = (g1, g2, minuto)
                else:                                   # eliminatorias
                    if estado == "post":
                        w = eh if gh > ga else (ea if ga > gh else None)
                        for c, eq in ((h, eh), (a, ea)):
                            if c.get("winner"):
                                w = eq
                        if w:
                            self.ko_reales[par] = w
                            self.ko_espn_ganadores[par] = w
                            info["ganador"] = w
                        self.finales_espn[par] = (eh, ea, gh, ga)
                    if estado != "pre" or par not in self.ko_info:
                        self.ko_info[par] = info
            except Exception:
                continue
        self.en_vivo = vivos
        if self._absorber_finales():
            print("  [elo] resultado(s) absorbidos al rating sin esperar al CSV")

    @staticmethod
    def _minuto(st):
        txt = st.get("displayClock") or ""
        dig = ""
        for ch in txt:
            if ch.isdigit():
                dig += ch
            elif dig:
                break
        m = int(dig) if dig else 45 * (st.get("period") or 1)
        return max(0, min(90, m))

    def firma(self):
        """Huella del estado observable: si cambia, hay que re-simular."""
        f = []
        for p in self.fixtures:
            f.append((p["home_team"], p.get("_real"), p.get("_vivo")))
        f.append(tuple(sorted((tuple(sorted(k)), v) for k, v in self.ko_reales.items())))
        return hash(tuple(map(str, f)))

    def hay_vivo(self):
        return any("_vivo" in p for p in self.fixtures) or any(
            i["estado"] == "in" for i in self.ko_info.values())

    # ------------------------------------------------------- simulacion

    def simular(self, n):
        rng = random.Random()
        stats = defaultdict(lambda: defaultdict(int))
        # por llave (M73..M104): quien ocupo cada lado y quien la gano
        cuadro = defaultdict(lambda: {"A": defaultdict(int),
                                      "B": defaultdict(int),
                                      "W": defaultdict(int)})
        for _ in range(n):
            pos, ganadores, campeon, r32_in, cruces = simular_torneo(
                self.fpg, self.base, self.modelo, self.prm, rng,
                ko_reales=self.ko_reales)
            for mid, (a, b) in cruces.items():
                cuadro[mid]["A"][a] += 1
                cuadro[mid]["B"][b] += 1
                cuadro[mid]["W"][ganadores[mid]] += 1
            for L in self.grupos:
                stats[pos["1" + L]]["pos1"] += 1
                stats[pos["2" + L]]["pos2"] += 1
            for k, e in pos.items():
                if k.startswith("T"):
                    stats[e]["t3q"] += 1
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
        return {"n": n, "equipos": {e: dict(d) for e, d in stats.items()},
                "cuadro": {m: {k: dict(v) for k, v in d.items()}
                           for m, d in cuadro.items()},
                "ts": time.time()}

    # ------------------------------------------------------- probabilidades

    def _probs_partido(self, p):
        """1X2 y marcador final mas probable, condicionado al estado actual."""
        if "_real" in p:
            g1, g2 = p["_real"]
            return {"p1": 1.0 if g1 > g2 else 0.0,
                    "px": 1.0 if g1 == g2 else 0.0,
                    "p2": 1.0 if g2 > g1 else 0.0,
                    "marcador_prob": f"{g1}-{g2}"}
        if "_vivo" not in p:      # partido futuro: matriz completa con DC
            pw, pd, pl = self.modelo.probs_1x2(p["_ea"], p["_eb"])
            i, j, _ = self.modelo.marcador_mas_probable(p["_ea"], p["_eb"])
            return {"p1": pw, "px": pd, "p2": pl, "marcador_prob": f"{i}-{j}"}
        # partido en vivo: solo se proyecta el tiempo restante
        la, lb = self.modelo.lambdas(p["_ea"], p["_eb"])
        g1, g2, minuto = p["_vivo"]
        f = max(0.0, (90.0 - minuto) / 90.0)
        la, lb = la * f, lb * f
        pa = [math.exp(-la) * la ** i / math.factorial(i) for i in range(MAX_GOLES + 1)]
        pb = [math.exp(-lb) * lb ** j / math.factorial(j) for j in range(MAX_GOLES + 1)]
        p1 = px = p2 = 0.0
        mejor, mi, mj = -1.0, 0, 0
        for i in range(MAX_GOLES + 1):
            for j in range(MAX_GOLES + 1):
                pr = pa[i] * pb[j]
                ta, tb = g1 + i, g2 + j
                if ta > tb:
                    p1 += pr
                elif ta == tb:
                    px += pr
                else:
                    p2 += pr
                if pr > mejor:
                    mejor, mi, mj = pr, ta, tb
        return {"p1": p1, "px": px, "p2": p2, "marcador_prob": f"{mi}-{mj}"}

    def _prob_pasa_ko(self, info):
        """P(avanza) en una eliminatoria, condicionada si esta en vivo."""
        a, b = info["local"], info["visita"]
        if a not in self.base or b not in self.base:
            return None
        bono = self.prm["bono_local"] * self.prm["factor_local_ko"]
        ea = self.base[a] + (bono if a in ANFITRIONES else 0)
        eb = self.base[b] + (bono if b in ANFITRIONES else 0)
        ppen = min(0.62, max(0.38, 0.5 + (ea - eb) / 4000.0))
        p = {"_ea": ea, "_eb": eb}
        if info["estado"] == "in" and info["marcador"]:
            g1, g2 = map(int, info["marcador"].split("-"))
            p["_vivo"] = (g1, g2, info["minuto"] or 45)
        r = self._probs_partido(p)
        return r["p1"] + r["px"] * ppen

    # ------------------------------------------------------- payload JSON

    def payload(self, stats):
        n = max(1, stats["n"])
        st = stats["equipos"]

        partidos = []
        for p in self.fixtures:
            pr = self._probs_partido(p)
            estado = "final" if "_real" in p else ("vivo" if "_vivo" in p else "pre")
            marcador = None
            minuto = None
            if "_real" in p:
                marcador = f"{p['_real'][0]}-{p['_real'][1]}"
            elif "_vivo" in p:
                marcador = f"{p['_vivo'][0]}-{p['_vivo'][1]}"
                minuto = p["_vivo"][2]
            item = {
                "fecha": p["date"], "grupo": self.equipo_grupo[p["home_team"]],
                "ciudad": p["city"], "local": p["home_team"],
                "visita": p["away_team"], "estado": estado,
                "marcador": marcador, "minuto": minuto,
                "p1": round(pr["p1"], 3), "px": round(pr["px"], 3),
                "p2": round(pr["p2"], 3), "marcador_prob": pr["marcador_prob"],
            }
            if "_pre_p1" in p:
                item["pre_p1"] = round(p["_pre_p1"], 3)
                item["pre_px"] = round(p["_pre_px"], 3)
                item["pre_p2"] = round(p["_pre_p2"], 3)
                item["pre_marcador_prob"] = p["_pre_marcador_prob"]
            partidos.append(item)

        eliminatorias = []
        for par, info in sorted(self.ko_info.items(),
                                key=lambda kv: kv[1].get("fecha") or ""):
            d = dict(info)
            if d["estado"] != "post" and d["estado"] != "final":
                pp = self._prob_pasa_ko(info)
                if pp is not None:
                    d["p_pasa_local"] = round(pp, 3)
            eliminatorias.append(d)

        grupos = {}
        for L, eqs in sorted(self.grupos.items()):
            filas = []
            for e in eqs:
                s = st.get(e, {})
                filas.append({
                    "equipo": e, "elo": round(self.base[e]),
                    "p1": s.get("pos1", 0) / n, "p2": s.get("pos2", 0) / n,
                    "p3q": s.get("t3q", 0) / n,
                    "clasifica": s.get("r32", 0) / n,
                })
            filas.sort(key=lambda x: -(x["p1"] * 3 + x["p2"] * 2 + x["p3q"]))
            grupos[L] = filas

        torneo = []
        for e in sorted(self.base, key=lambda x: -st.get(x, {}).get("campeon", 0)):
            s = st.get(e, {})
            torneo.append({
                "equipo": e, "grupo": self.equipo_grupo[e],
                "elo": round(self.base[e]),
                "r32": s.get("r32", 0) / n, "r16": s.get("r16", 0) / n,
                "cuartos": s.get("cuartos", 0) / n, "semis": s.get("semis", 0) / n,
                "final": s.get("final", 0) / n, "campeon": s.get("campeon", 0) / n,
            })

        def _etq(k):
            if k.startswith("M"):
                return "Ganador " + k
            if k.startswith("T"):
                return "3.º (" + "/".join(SLOTS_TERCEROS["M" + k[1:]]) + ")"
            return f"{k[0]}.º grupo {k[1]}"

        def _top(d, cuantos=3):
            return [{"equipo": e, "p": round(v / n, 3)} for e, v in
                    sorted(d.items(), key=lambda kv: -kv[1])[:cuantos]]

        cuadro = []
        cdata = stats.get("cuadro", {})
        rondas = [("Ronda de 32", R32), ("Octavos de final", R16),
                  ("Cuartos de final", QF), ("Semifinales", SF),
                  ("FINAL", [("M104", "M101", "M102")])]
        for nombre, defs in rondas:
            llaves = []
            for mid, ka, kb in defs:
                c = cdata.get(mid, {})
                llaves.append({
                    "id": mid,
                    "etiqueta": f"{_etq(ka)} vs {_etq(kb)}",
                    "ladoA": _top(c.get("A", {})),
                    "ladoB": _top(c.get("B", {})),
                    "ganador": _top(c.get("W", {}), 2),
                })
            cuadro.append({"ronda": nombre, "llaves": llaves})

        return {
            "actualizado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "simulaciones": n,
            "sim_ts": stats["ts"],
            "fuente_vivo_ok": bool(self.espn_ok and time.time() - self.espn_ok < 120),
            "hay_vivo": self.hay_vivo(),
            "elo_absorbidos": len(self._absorbidos),
            "evaluacion": {
                "n": self._eval["n"],
                "log_loss": round(self._eval["ll"] / self._eval["n"], 4)
                            if self._eval["n"] else None,
                "acierto": round(self._eval["ok"] / self._eval["n"], 3)
                           if self._eval["n"] else None,
            },
            "partidos": partidos,
            "eliminatorias": eliminatorias,
            "grupos": grupos,
            "torneo": torneo,
            "cuadro": cuadro,
        }