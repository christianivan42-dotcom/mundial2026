# -*- coding: utf-8 -*-
"""
Servidor del predictor en tiempo real del Mundial 2026.

    python server.py            ->  http://localhost:8000

Bucle de actualizacion (hilo de fondo):
  - cada 30 s   : consulta el marcador en vivo (ESPN) y refresca el panel
  - cada 10 min : re-descarga resultados confirmados y recalcula el Elo
  - re-simula el torneo completo cuando algo cambia (gol, final de partido),
    cada 2 min si hay partidos en curso, o cada 15 min en reposo.
"""
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "src"))

from motor_vivo import EstadoTorneo  # noqa: E402

PUERTO = 8000
SIMS_VIVO = 4000      # iteraciones cuando hay partidos en curso (rapidez)
SIMS_REPOSO = 10000   # iteraciones cuando no hay nada en vivo (precision)

ESTADO = {"json": json.dumps({"estado": "cargando"}), "listo": False}


def bucle(motor):
    ultima_csv = time.time()
    ultima_sim = 0.0
    firma_ant = None
    stats = None
    while True:
        try:
            ahora = time.time()
            if ahora - ultima_csv > 600:
                if motor.refrescar_csv():
                    print("[csv] resultados confirmados refrescados")
                ultima_csv = ahora
            motor.aplicar_espn()

            firma = motor.firma()
            vivo = motor.hay_vivo()
            limite = 120 if vivo else 900
            if stats is None or firma != firma_ant or ahora - ultima_sim > limite:
                n = SIMS_VIVO if vivo else SIMS_REPOSO
                t0 = time.time()
                stats = motor.simular(n)
                print(f"[sim] {n} simulaciones en {time.time() - t0:.1f}s "
                      f"(vivo={vivo})")
                ultima_sim = time.time()
                firma_ant = firma

            ESTADO["json"] = json.dumps(motor.payload(stats), ensure_ascii=False)
            ESTADO["listo"] = True
        except Exception as e:
            print("[bucle] error:", e)
        time.sleep(30)


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/estado"):
            cuerpo = ESTADO["json"].encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
            return
        ruta = "index.html" if self.path in ("/", "") else self.path.lstrip("/")
        archivo = os.path.normpath(os.path.join(BASE, "web", ruta))
        if not archivo.startswith(os.path.join(BASE, "web")) or \
                not os.path.isfile(archivo):
            self.send_error(404)
            return
        tipo = {"html": "text/html", "js": "text/javascript",
                "css": "text/css"}.get(archivo.rsplit(".", 1)[-1], "text/plain")
        with open(archivo, "rb") as f:
            cuerpo = f.read()
        self.send_response(200)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    motor = EstadoTorneo()
    threading.Thread(target=bucle, args=(motor,), daemon=True).start()
    print(f"\nPredictor en vivo -> http://localhost:{PUERTO}\n")
    ThreadingHTTPServer(("", PUERTO), Handler).serve_forever()
