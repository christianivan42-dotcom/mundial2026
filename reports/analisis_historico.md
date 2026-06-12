# Análisis histórico: Mundiales 2014, 2018 y 2022

Se estudiaron **los 64 partidos de cada edición** (192 en total), usando el rating Elo de cada selección *en la víspera de cada partido* (calculado sobre ~49.000 partidos internacionales desde 1872).

## Mundial 2014

- Partidos analizados: **64**
- Goles: **171** (2.67 por partido)
- Empates en 90': **13** (20 %)
- Sorpresas (perdió un favorito con +100 Elo de ventaja): **3**
- Marcadores más comunes: 2-1 (15 veces), 1-0 (12 veces), 0-0 (7 veces)

## Mundial 2018

- Partidos analizados: **64**
- Goles: **169** (2.64 por partido)
- Empates en 90': **13** (20 %)
- Sorpresas (perdió un favorito con +100 Elo de ventaja): **8**
- Marcadores más comunes: 1-0 (15 veces), 2-1 (14 veces), 2-0 (10 veces)

## Mundial 2022

- Partidos analizados: **64**
- Goles: **172** (2.69 por partido)
- Empates en 90': **15** (23 %)
- Sorpresas (perdió un favorito con +100 Elo de ventaja): **12**
- Marcadores más comunes: 2-0 (12 veces), 2-1 (11 veces), 1-0 (10 veces)

## ¿Cuánto pesa la diferencia de calidad? (los 192 partidos)

| Brecha Elo | Partidos | Ganó favorito | Empate | Ganó débil |
|---|---|---|---|---|
| 0–50 | 41 | 44 % | 24 % | 32 % |
| 50–100 | 31 | 65 % | 23 % | 13 % |
| 100–200 | 64 | 56 % | 22 % | 22 % |
| 200–+ | 56 | 66 % | 18 % | 16 % |

## Validación del modelo sobre esos 192 partidos

- **Log-loss** del modelo: **0.9831** (referencia azar puro = 1.0986; menor es mejor)
- Acierto del resultado 1X2: **57.8 %** (el azar acierta 33 %)

### Calibración (¿las probabilidades significan lo que dicen?)

| Prob. pronosticada al favorito | Partidos | Frecuencia real |
|---|---|---|
| 30%–40% | 30 | 37% |
| 40%–50% | 63 | 59% |
| 50%–60% | 46 | 61% |
| 60%–70% | 36 | 69% |
| 70%–80% | 14 | 64% |
| 80%–90% | 3 | 33% |

## Parámetros ajustados del modelo

- Muestras de entrenamiento (partidos competitivos 2010–2026): **10218 partidos**
- Poisson: `λ = exp(0.1555 + 0.1943·Δelo/100)` (goles esperados de un equipo según su ventaja de rating)
- Corrección Dixon-Coles: `ρ = -0.03` (ajusta la probabilidad de marcadores 0-0, 1-0, 0-1 y 1-1)
