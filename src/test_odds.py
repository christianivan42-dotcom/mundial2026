# -*- coding: utf-8 -*-
import json
import urllib.request

url = "https://site.api.espn.com/apis/site/v2/sports/soccer/fifa.world/scoreboard"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
data = json.load(urllib.request.urlopen(req, timeout=15))
for ev in data.get("events", [])[:6]:
    comp = ev["competitions"][0]
    od = comp.get("odds")
    print(ev.get("name"), "| odds type:", type(od).__name__,
          "| raw:", json.dumps(od)[:400])
    if od:
        o = od[0] if isinstance(od, list) else od
        if not isinstance(o, dict):
            continue
        print("   keys:", list(o.keys()))
        prov = o.get("provider") or {}
        print("   provider:", prov.get("name"))
        print("   details:", o.get("details"), "| o/u:", o.get("overUnder"))
        print("   moneyline raw:", json.dumps(o.get("moneyline"))[:500])
        print("   drawOdds raw:", json.dumps(o.get("drawOdds"))[:200])
