# Simulador del Mundial 2026

Modelo matemático-estadístico que estudia **todos los partidos de los Mundiales
2014, 2018 y 2022** (y en general ~49.000 partidos internacionales desde 1872)
para predecir el Mundial 2026 mediante simulación Monte Carlo.

## Instalación

**Requisito único: Python 3.9 o superior.** No necesita pip install ni dependencias externas — solo la biblioteca estándar.

### Windows
```powershell
# 1. Instalá Python 3 desde https://python.org (marcá "Add to PATH")
# 2. Abrí PowerShell o CMD
git clone https://github.com/TU_USUARIO/mundial2026.git
cd mundial2026
python server.py
# Abrí http://localhost:8000 en el navegador
```

### macOS
```bash
# 1. Instalá Python 3 (si no lo tenés)
brew install python3
# 2. Cloná y ejecutá
git clone https://github.com/TU_USUARIO/mundial2026.git
cd mundial2026
python3 server.py
# Abrí http://localhost:8000
```
> Si usás pyenv y sale error SSL: ejecutá `./run_server.sh` en vez de `python3 server.py`.

### Linux (Ubuntu/Debian)
```bash
sudo apt install python3 git -y
git clone https://github.com/TU_USUARIO/mundial2026.git
cd mundial2026
python3 server.py
# Abrí http://localhost:8000
```

### Verificar que funciona
```bash
curl http://localhost:8000/api/estado   # debe devolver JSON con partidos y probabilidades
```

## Cómo usarlo

```
python server.py           # PREDICTOR EN VIVO -> http://localhost:8000
python run_all.py          # corre todo: análisis + validación + simulación
python src/ver_inicio.py 2026-06-20   # pronósticos hasta una fecha dada
```

## Predictor en tiempo real (`server.py`)

Levanta un panel web en `http://localhost:8000` con tres vistas:

- **📅 Partidos por día**: cada partido con su probabilidad 1X2 y marcador más
  probable. Si el partido está EN VIVO, muestra marcador y minuto, y la
  probabilidad se recalcula proyectando solo el tiempo restante.
- **🧮 Grupos**: probabilidad de cada selección de terminar 1.º, 2.º, clasificar
  como mejor 3.º y de avanzar a la ronda de 32 — condicionado a lo ya jugado.
- **🌍 Torneo completo**: probabilidad de campeón y de alcanzar cada ronda para
  los 48 equipos, recalculada con cada gol.

Cómo se mantiene "en tiempo real":

| Cada | Acción |
|---|---|
| 30 s | Consulta el marcador y minuto en vivo (API pública de ESPN) y refresca el panel |
| 2 min (si hay juego) | Re-simula el torneo completo (4.000 iteraciones) condicionado al marcador actual |
| 10 min | Re-descarga los resultados confirmados y **recalcula el Elo** con lo ya jugado |
| 15 min (en reposo) | Re-simulación de precisión (10.000 iteraciones) |

La simulación condicionada respeta: resultados finales (fijos), partidos en
curso (se parte del marcador real y se simula solo el resto del reloj con
Poisson proporcional), y eliminatorias ya decididas (incluidos penales, vía
`shootouts.csv` y el ganador que reporta ESPN).

## Autonomía: el modelo se retroalimenta solo

| Mecanismo | Cuándo | Qué hace |
|---|---|---|
| Condicionamiento | al instante | El resultado/marcador real reemplaza la simulación de ese partido |
| **Elo inmediato** | al pitazo final | Aplica la actualización Elo (K=60, margen de goles) sin esperar al dataset; cuando el CSV de GitHub incorpora el partido, el delta provisional se descarta y se recalcula desde la fuente (sin doble conteo) |
| **Autoevaluación** | al pitazo final | Anota en `reports/bitacora_evaluacion.csv` su pronóstico pre-partido vs. lo ocurrido, y lleva log-loss y % de acierto acumulados (visibles en el encabezado del panel) |
| **Re-ajuste diario** | cada 24 h | Re-estima los parámetros del modelo de goles (a, b, ρ) con todos los partidos nuevos |

Qué NO hace a propósito: re-ajustar parámetros con los pocos partidos del
propio Mundial (con n<100 sería ajustarse al ruido, no aprender). La bitácora
existe justo para decidir con evidencia si el modelo está descalibrado.

## Apostador en papel (`src/apostador.py`) — ¿el modelo le gana al mercado?

Pestaña **🎰 Apuestas (papel)** del panel. Es un simulador de *paper trading*:
**dinero ficticio, sin conexión a ninguna casa de apuestas para operar.** Sirve
para una sola cosa, honesta y sin riesgo: medir si el modelo encuentra valor.

Cómo decide cada apuesta:

1. Lee las cuotas **reales** de DraftKings (vía ESPN) de cada partido.
2. Las pasa a probabilidad implícita y les quita el margen de la casa (de-vig).
3. Calcula el *valor esperado* de cada resultado: `p_modelo × cuota − 1`.
4. Si supera el umbral (≥5% por defecto), apuesta con **Kelly fraccionado**
   (¼ de Kelly, tope 5% de banca) — más cuando el valor es alto, poco cuando
   es marginal.
5. Liquida con el resultado real y registra ROI, yield y % de acierto.

**Stop-loss (el "y si falla"):** si la banca virtual cae al 50% inicial, el
apostador **se detiene y lo reporta** — no se "apaga con miedo", es un
cortacircuitos de riesgo como el de cualquier sistema de trading. Significa,
con evidencia, que el modelo *no* está batiendo al mercado (lo más común).

Config editable en `data/cartera.json` (`config`). Para reiniciar la banca,
borra ese archivo. Lo importante: si tras decenas de apuestas el yield no es
claramente positivo, la conclusión correcta es no apostar dinero real.

> Nota de diseño: no se construyó un bot que apueste dinero real ni un agente
> con "auto-preservación". Lo primero viola los términos de las casas y es de
> pérdida esperada; lo segundo es un anti-patrón de seguridad. El paper trading
> da la parte valiosa (¿hay edge?) sin el daño.

Resultados en la carpeta `reports/`:

| Archivo | Contenido |
|---|---|
| `analisis_historico.md` | Estudio partido a partido de 2014/2018/2022: goles, sorpresas, peso de la diferencia de calidad, calibración del modelo |
| `validacion_backtest.md` | Qué habría pronosticado el modelo la víspera de cada Mundial anterior vs. lo que realmente pasó |
| `predicciones_2026.md` | Probabilidades de campeón y de avance por ronda de los 48 equipos + pronóstico de los 72 partidos de grupos |
| `prob_avance_2026.csv` / `partidos_grupos_2026.csv` | Lo mismo en CSV para Excel |

## Cómo funciona el modelo

**1. Ratings Elo (la "memoria" del modelo).** Se recorren cronológicamente los
~49.000 partidos internacionales de `data/results.csv` (actualizado al
10-jun-2026, víspera del Mundial). Cada partido actualiza el rating de ambas
selecciones con un factor K según la importancia del torneo (Mundial=60,
torneos continentales=50, eliminatorias=40, amistosos=20), multiplicador por
margen de goles y ventaja de local de 80 puntos. Esto captura *implícitamente*
forma reciente, generaciones de jugadores, crisis institucionales, etc.

**2. Modelo de goles (Poisson + Dixon-Coles).** Sobre 10.218 partidos
competitivos 2010–2026 se ajustó por máxima verosimilitud:

```
goles esperados = exp(0.1555 + 0.1943 · Δelo/100)      ρ (Dixon-Coles) = -0.03
```

Con eso, cada partido se convierte en una matriz de probabilidades de
marcador (0-0, 1-0, …), de la que se muestrea en cada simulación. Las
eliminatorias resuelven prórroga (Poisson a ritmo reducido) y penales
(~moneda al aire con leve sesgo por calidad, como indica la historia).

**3. Factores contextuales del 2026** (sede real de cada partido de grupos,
tomada del calendario oficial):

- **Localía**: +60 Elo a México/EE.UU./Canadá en su país; +25 a México cuando
  juega en EE.UU. (afluencia); 50 % del bono en eliminatorias.
- **Altitud**: −12 Elo en Ciudad de México (2240 m) y Guadalajara (1566 m)
  para selecciones no habituadas (México, Ecuador, Colombia y Sudáfrica no sufren).
- **Calor**: −8 Elo para selecciones de clima frío en estadios *sin techo* de
  ciudades calurosas (Monterrey, Miami, Kansas City, Filadelfia, N. Jersey).
  Dallas, Houston, Atlanta, L.A. y Vancouver tienen techo y se neutralizan.
- **Lesiones**: bajas confirmadas a 11-jun-2026 ya cargadas (Rodrygo/Militão,
  Ekitiké, Gnabry/ter Stegen, Xavi Simons/Timber, Mitoma, Davies).
- **Economía / política / salud / moral**: ajustables en
  `data/ajustes_2026.json` (`contexto_elo`). Por defecto 0 — la mayor parte de
  esos efectos ya viaja dentro del Elo (se refleja en los resultados), y no
  existe evidencia estadística robusta para cuantificarlos por separado.

Todo es editable en `data/ajustes_2026.json` (bonos, penalizaciones, número de
simulaciones, semilla, ajustes por equipo en puntos Elo). Referencia: −25 ≈
perder una figura; −50 ≈ crisis grave.

**4. Monte Carlo.** El torneo completo (72 partidos de grupos con su sede real
+ ronda de 32 con los 8 mejores terceros según el cuadro oficial FIFA +
eliminatorias hasta la final) se simula **20.000 veces** y se cuentan
frecuencias: eso da las probabilidades.

## ¿Funciona? (validación honesta)

- Sobre los 192 partidos de 2014+2018+2022 (con el Elo de la víspera de cada
  partido): **log-loss 0.983** (azar = 1.099) y **57.8 %** de acierto del 1X2
  (azar = 33 %). La calibración por tramos es razonable.
- Situado la víspera de cada Mundial anterior, el campeón real fue: 2014
  Alemania → favorito nº 3 del modelo (15.8 %); 2018 Francia → nº 6 (5.7 %, fue
  un Mundial caótico); 2022 Argentina → nº 2 (22.6 %).
- **Límite fundamental**: el fútbol es de baja anotación y alta varianza. El
  máximo favorito de un Mundial ronda 20–25 %, es decir, *lo más probable es
  que NO gane*. El valor del modelo está en probabilidades bien calibradas,
  no en "adivinar" resultados secos.

## Estructura

```
mundial2026/
├── run_all.py              # pipeline completo
├── data/
│   ├── results.csv         # 49.478 partidos internacionales (1872–2026)
│   └── ajustes_2026.json   # parámetros y ajustes editables
├── src/
│   ├── wc_common.py        # motor: Elo + Poisson/Dixon-Coles + simulador
│   ├── analizar_historia.py
│   ├── validar_retro.py
│   ├── simular_2026.py
│   └── ver_inicio.py
└── reports/                # salidas (markdown + CSV)
```

Para actualizar datos durante el torneo: vuelve a descargar `results.csv` de
[github.com/martj42/international_results](https://github.com/martj42/international_results)
y re-ejecuta `run_all.py` — los ratings absorberán los partidos ya jugados.
