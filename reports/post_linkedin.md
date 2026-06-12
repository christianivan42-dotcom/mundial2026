🏆 Predictor del Mundial 2026 en Python puro (sin librerías).

Motor: Elo sobre 49.000 partidos + Poisson/Dixon-Coles para goles + Monte Carlo condicionado con ESPN en vivo.

Cada 30s consulta el marcador real, cada pitazo recalcula, y se auto-evalúa. Probado en los 192 partidos de 2014/2018/2022: acierta el 58% de los resultados (1X2), el azar es 33%.

Corre con `python server.py`, se ve en http://localhost:8000, y se edita todo desde un JSON.

#Mundial2026 #Python #DataScience #MonteCarlo