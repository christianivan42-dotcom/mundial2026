# Impacto de las variables adicionales sobre los 192 partidos históricos

Se comparó el rendimiento del modelo **sin** y **con** las variables
de `contexto_avanzado.json` (PIB, Gini, valor mercado, carga física,
experiencia, clubes) + momentum (forma reciente) sobre los 192 partidos
de los Mundiales 2014, 2018 y 2022.

| Métrica | Base (solo Elo) | Con mejoras | Diferencia |
|---|---|---|---|
| Log-loss | 0.9831 | 0.9792 | -0.0039 |
| Acierto 1X2 | 57.8% | 57.8% | +0.0 pp |

*Nota: los datos de PIB, valor mercado, etc. son de 2024-2026 y se aplican
retroactivamente, lo cual es un proxy imperfecto. La validación real
será contra los resultados del Mundial 2026.*
