⚽ ¿Cuánta chance tiene REALMENTE tu selección de ganar el Mundial?

Armé un predictor en Python que mastica ~49.000 partidos desde 1872, les aplica Elo, Poisson, Dixon-Coles, Monte Carlo… y los tira todos a una interfaz web que se actualiza en vivo con ESPN cada 30 segundos.

🎲 ¿Qué chances tiene cada equipo AHORA MISMO?

Top 5 de campeón (al 11-jun-2026):
• 🇪🇸 España — 26%
• 🇦🇷 Argentina — 21%
• 🇫🇷 Francia — 12%
• 🏴󠁧󠁢󠁥󠁮󠁧󠁿 Inglaterra — 10%
• 🇧🇷 Brasil — 5%

📊 Lo divertido: el modelo no adivina — asigna probabilidades y se va corrigiendo solo con cada gol real. Cuando un partido está EN VIVO, te muestra la predicción original vs el ajuste minuto a minuto.

🧮 Variables que mastica:
→ Ratings Elo con momentum (últimos 10 partidos)
→ Poisson/Dixon-Coles para goles esperados
→ Sede real: +60 Elo por localía, −12 por altitud, −8 por calor
→ PIB per cápita, valor de mercado del plantel, experiencia en Mundiales
→ Sin librerías externas. Python puro.

🌎 El código es abierto, corre en localhost y se edita desde JSONs.

¿Jugás con datos? Clonalo, corré python server.py y empezá a jugar con las probabilidades. O mejor: decime qué variable le falta y la codeamos. 🚀

#Mundial2026 #DataScience #Python #MachineLearning #FootballAnalytics #MonteCarlo #ELO #Probabilidades #FIFAWorldCup #OpenSource