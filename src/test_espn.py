# -*- coding: utf-8 -*-
"""Prueba rapida del API publico de ESPN (marcadores en vivo del Mundial)."""
import json
import urllib.request

URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard"
req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=15) as r:
    data = json.load(r)

print("eventos:", len(data.get("events", [])))
for ev in data.get("events", [])[:10]:
    comp = ev["competitions"][0]
    st = ev["status"]
    equipos = {c["homeAway"]: c for c in comp["competitors"]}
    h, a = equipos["home"], equipos["away"]
    print(f"  {ev.get('date')} | {h['team']['displayName']} {h.get('score')} - "
          f"{a.get('score')} {a['team']['displayName']} | estado={st['type']['state']} "
          f"reloj={st.get('displayClock')} periodo={st.get('period')}")
