# Simulador del Mundial 2026

Modelo matemático-estadístico que estudia **~49.000 partidos internacionales desde 1872** para predecir el Mundial 2026 mediante simulación Monte Carlo, actualizándose en tiempo real con datos de ESPN.

**Validación:** sobre los 192 partidos de los Mundiales 2014, 2018 y 2022, el modelo acierta el **57.8%** de los resultados 1X2 (azar = 33%) con un log-loss de 0.983.

## Instalación

**Requisito único: Python 3.9 o superior.** No necesita pip install ni dependencias externas — solo la biblioteca estándar.

### Windows
```powershell
git clone https://github.com/TU_USUARIO/mundial2026.git
cd mundial2026
python server.py
# Abrí http://localhost:8000 en el navegador
```

### macOS
```bash
brew install python3
git clone https://github.com/TU_USUARIO/mundial2026.git
cd mundial2026
python3 server.py
```
> Si usás pyenv y sale error SSL: ejecutá `./run_server.sh` en vez de `python3 server.py`.

### Linux
```bash
sudo apt install python3 git -y
git clone https://github.com/TU_USUARIO/mundial2026.git
cd mundial2026
python3 server.py
```

### Verificar que funciona
```bash
curl http://localhost:8000/api/estado   # debe devolver JSON con partidos y probabilidades
```

## Cómo usarlo

```
python server.py                        # predictor en vivo → http://localhost:8000
python run_all.py                       # análisis histórico + backtest + simulación 2026
python src/ver_inicio.py 2026-06-20     # pronósticos hasta una fecha dada
```

## Panel web — 4 vistas

Abrí `http://localhost:8000`:

| Vista | Descripción |
|---|---|
| 📅 **Partidos por día** | Probabilidad 1X2 y marcador más probable de cada partido. Si está EN VIVO, muestra la predicción original junto al ajuste en tiempo real (con marcador y minuto actuales). |
| 🧮 **Grupos** | Probabilidad de cada selección de terminar 1.º, 2.º, 3.º clasificado y de avanzar a ronda de 32. |
| 🗂️ **Cuadro** | Bracket completo proyectado con los ocupantes más probables de cada llave y sus probabilidades. |
| 🌍 **Torneo completo** | Ranking de los 48 equipos con probabilidad de llegar a cada ronda y de ser campeón. |

## Cómo funciona el modelo

### 1. Ratings Elo — la "memoria" (`src/wc_common.py → pase_elo()`)
Se recorren cronológicamente **~49.000 partidos** de `data/results.csv`. Cada partido ajusta el rating con K según importancia (Mundial=60, Euro/Copa=50, Eliminatorias=40, Amistoso=20) y multiplicador por margen de goles. Esto captura *implícitamente* forma reciente, crisis, cambios generacionales.

### 2. Forma reciente — momentum (`src/wc_common.py → pase_elo()`)
El promedio de los **últimos 10 deltas Elo** de cada equipo se suma como bono de momentum (factor configurable en `momentum_factor`). Un equipo que viene de racha positiva recibe +5 a +15 Elo extra.

### 3. Modelo de goles Poisson + Dixon-Coles (`src/wc_common.py → ajustar_poisson(), ajustar_rho()`)
Sobre 10.218 partidos competitivos 2010–2026 se ajustó por máxima verosimilitud (Newton-Raphson):
```
λ = exp(a + b × ΔElo/100)      ρ (Dixon-Coles) = -0.03
```
La corrección Dixon-Coles ajusta las probabilidades de empates 0-0 y 1-1, muy comunes en fútbol.

### 4. Factores contextuales del 2026 (`src/simular_2026.py → elo_efectivo()`)

| Factor | Efecto | Config |
|---|---|---|
| 🏟️ **Localía** | +60 Elo al anfitrión; +25 a México en EE.UU. | `bono_local`, `bono_mexico_en_eua` |
| ⛰️ **Altitud** | −12 Elo en CDMX (2240m) y Guadalajara (1566m) | `penal_altitud` |
| 🌡️ **Calor** | −8 Elo en estadios sin techo de ciudades calurosas | `penal_calor` |
| 🤕 **Lesiones** | −10 a −20 Elo por bajas confirmadas | `lesiones_elo` |

### 5. Variables socio-económicas (`data/contexto_avanzado.json` + `src/simular_2026.py → calcular_ajuste_avanzado()`)
Para los 48 equipos, se traducen a puntos Elo:

| Variable | Impacto típico |
|---|---|
| 💰 PIB per cápita | Suiza +6.8, RD Congo −1.2 |
| 📊 Desigualdad (Gini) | Países más desiguales penalizan |
| ⚽ Valor de mercado del plantel | Inglaterra +16, Haití −1.5 |
| 💪 Carga física (minutos) | Sobrecarga >3000 min penaliza |
| 🏆 Experiencia en Mundiales | Brasil +40, Uzbekistán −6 |
| 🏟️ Coeficiente de clubes | España +16, Jordán −14 |

### 6. Monte Carlo (`src/simular_2026.py → simular_torneo()`)
El torneo completo se simula **4.000–20.000 veces** condicionado a:
- Resultados reales ya jugados (fijos)
- Partidos en vivo (simula solo el tiempo restante con Poisson proporcional)
- Eliminatorias ya decididas (incluye penales)

## En tiempo real — ciclo de actualización (`server.py` + `src/motor_vivo.py`)

| Cada | Acción |
|---|---|
| **30 s** | API pública de ESPN: marcador y minuto en vivo |
| **Pitazo final** | Elo inmediato (K=60) sin esperar al dataset oficial |
| **10 min** | Re-descarga `results.csv` de GitHub → recalcula Elo |
| **2 min (con juego)** | Re-simulación condicionada (4.000 iteraciones) |
| **15 min (reposo)** | Re-simulación de precisión (10.000 iteraciones) |
| **24 h** | Re-estima parámetros del modelo de goles (a, b, ρ) |
| **Cada pitazo** | Bitácora: pronóstico vs realidad en `reports/bitacora_evaluacion.csv` |

## Estructura del proyecto

```
mundial2026/
├── server.py                # servidor HTTP + predictor en vivo
├── run_all.py               # pipeline completo
├── run_server.sh            # arranque con fix SSL (macOS + pyenv)
├── data/
│   ├── results.csv          # 49.478 partidos internacionales (1872–2026)
│   ├── shootouts.csv        # definiciones por penales en Mundiales
│   ├── ajustes_2026.json    # parámetros editables (localía, altitud, calor, lesiones, momentum, pesos)
│   └── contexto_avanzado.json  # PIB, Gini, valor mercado, minutos, experiencia, clubes (48 equipos)
├── src/
│   ├── wc_common.py         # motor: Elo + momentum + Poisson/Dixon-Coles + simulador
│   ├── simular_2026.py      # calendario, grupos, factores sede, ajuste avanzado, Monte Carlo 2026
│   ├── motor_vivo.py        # motor en tiempo real: ESPN, GitHub, condicionamiento
│   ├── analizar_historia.py # análisis histórico de 2014/2018/2022
│   ├── validar_retro.py     # backtest: qué habría dicho el modelo
│   └── ver_inicio.py        # pronósticos hasta una fecha dada
├── web/
│   └── index.html           # panel interactivo (4 vistas, JavaScript vanilla)
└── reports/                 # salidas (markdown + CSV)
    ├── analisis_historico.md
    ├── validacion_backtest.md
    ├── predicciones_2026.md
    ├── prob_avance_2026.csv
    ├── partidos_grupos_2026.csv
    └── bitacora_evaluacion.csv
```

## Personalización

Todo se edita sin tocar código Python:

- **`data/ajustes_2026.json`**: número de simulaciones, semilla, bonos por localía, penalizaciones (altitud/calor), lesiones, momentum_factor, pesos del contexto avanzado. Referencia: −25 ≈ perder una figura; −50 ≈ crisis grave.
- **`data/contexto_avanzado.json`**: datos crudos de los 48 equipos (PIB, Gini, valor mercado, etc.). Si un dato está mal, se corrige acá.
- Para desactivar cualquier variable, poné su peso en 0 o `"activo": false`.

## ¿Qué tan bueno es el modelo?

- **192 partidos de 2014+2018+2022**: log-loss 0.983 (azar=1.099), 57.8% acierto 1X2 (azar=33%).
- Campeón real en backtest: 2014 Alemania (#3 favorito, 15.8%), 2018 Francia (#6, 5.7%), 2022 Argentina (#2, 22.6%).
- **Límite fundamental**: el fútbol tiene mucha varianza. El favorito máximo ronda 20–25%. El valor del modelo está en probabilidades calibradas, no en "adivinar" resultados secos.