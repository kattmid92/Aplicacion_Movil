# Sistema Probabilístico de Fútbol v4

Predicciones calibradas de mercados de fútbol (1X2, Over/Under, BTTS, marcador exacto) usando un pipeline de 22 capas sobre modelos estadísticos y ML. Deploy local con Streamlit.

---

## Pipeline principal

```
Fuentes de datos
  football-data.co.uk (CSV)  ·  Understat  ·  FBref  ·  ESPN API  ·  API-Football
            │
            ▼
    scripts/datos/descargar_y_entrenar.py   ←  entrenamiento (10 fases)
    scripts/datos/actualizar_fixtures_restantes.py  ←  scraping + predicciones diarias
            │
            ▼
    motor/predictor_avanzado.py  (22 capas)
    ┌──────────────────────────────────────────────────────────┐
    │  Dixon-Coles MLE (decay 365d)  →  lambdas base           │
    │  + Forma reciente ELO-ponderada  ±9%                     │
    │  + xG Understat/FBref  blend 30%                         │
    │  + H2H · árbitro · altitud · fatiga · ventaja local      │
    │  + HalfTime factor · racha local/visitante               │
    │  + Clima (Open-Meteo) · importancia de jugadores         │
    │  + Ensemble: DC 70% + Poisson 30%  →  XGBoost 25% blend │
    │  + Calibración por liga (temperature scaling)            │
    │  + Motor de riesgo  VERDE / AMARILLO / ROJO              │
    └──────────────────────────────────────────────────────────┘
            │
            ▼
    Dashboard Streamlit (local)  ·  datos/  ←  JSON / CSV / PKL
```

---

## Estructura

```
01.Probabilidad_futbol/
├── motor/
│   ├── predictor_avanzado.py     ← pipeline principal (22 capas)
│   ├── dixon_coles.py            ← Dixon-Coles MLE con decay temporal
│   ├── poisson_bivariado.py      ← Karlis-Ntzoufras
│   ├── modelo_xgb.py             ← XGBoost 18 features
│   ├── inplay.py                 ← modelo en vivo Poisson + HT
│   ├── modelo_ht.py              ← tabla HT→FT
│   ├── over_under_market.py      ← blend over/under con mercado
│   ├── optimizador_ensemble.py   ← grid search pesos ensemble
│   ├── calibracion.py            ← isotónica / sigmoide / beta
│   ├── riesgo.py                 ← banderas VERDE/AMARILLO/ROJO
│   ├── cuotas.py                 ← Power Method (Štrumbelj 2014)
│   ├── deriva.py                 ← PSI + KS-test
│   ├── backtest.py               ← walk-forward con bootstrap IC
│   ├── features.py               ← ~60 features por partido
│   ├── credenciales.py           ← lectura de env vars / .env
│   └── ...otros módulos de capa
├── scrapers/
│   ├── clima.py                  ← Open-Meteo
│   ├── tabla_espn.py             ← posiciones / motivación
│   ├── understat.py              ← xG Understat
│   └── fbref.py                  ← xG FBref
├── ingesta_datos/
│   ├── cargador_csv.py
│   ├── normalizador.py
│   ├── validador.py
│   └── scraper_respaldo.py       ← descarga CSVs football-data.co.uk
├── interfaz/paginas/
│   ├── tablero.py
│   ├── detalle_partido.py
│   ├── panel_envivo.py
│   ├── vista_backtest.py
│   ├── comparar_modelos.py
│   ├── centro_simulaciones.py
│   └── panel_que_pasaria.py
├── pruebas/                      ← pytest + Hypothesis
├── datos/
│   ├── historicos/               ← datos cerrados hasta 2025-12-31
│   ├── incremental/2026/         ← datos vivos del año actual
│   ├── cache/                    ← JSON regenerables  (ignorados en git)
│   ├── procesados/               ← datasets consolidados
│   ├── modelos/                  ← modelos entrenados pesados
│   ├── reportes/                 ← backtest, validación, métricas
│   ├── parametros_dixon_coles.json
│   ├── parametros_poisson.json
│   ├── pesos_ensemble.json
│   ├── xgb_standalone.pkl        ← convención legacy, ignorado en git
│   └── modelo_ht.pkl             ← convención legacy, ignorado en git
├── scripts/
│   ├── datos/
│   │   ├── descargar_y_entrenar.py       ← pipeline de entrenamiento completo
│   │   └── actualizar_fixtures_restantes.py  ← scraper + predicciones diarias
│   ├── diagnostico/
│   └── windows/
├── config.yaml                   ← parámetros centralizados
└── requirements.txt
```

---

## Arranque rápido

```bash
# 1. Entorno virtual
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate     # Linux/macOS

# 2. Dependencias
pip install -r requirements.txt

# 3. Variables de entorno
cp .env.example .env            # editar con tus API keys

# 4. Entrenar modelos (primera vez)
python scripts/datos/descargar_y_entrenar.py

# 5. Actualizar predicciones
python scripts/datos/actualizar_fixtures_restantes.py

# 6. Dashboard
streamlit run app_streamlit.py
```

---

## Variables de entorno (`.env`)

```env
APIFOOTBALL_KEY=
APIFOOTBALL_KEY_2=
APIFOOTBALL_KEY_3=
ODDS_API_KEY=
OPENAI_API_KEY=
OPENAI_MODEL=gpt-4.1-mini

# Alertas push (opcional)
SLACK_WEBHOOK_URL=
TELEGRAM_BOT_TOKEN=
TELEGRAM_CHAT_ID=
```

---

## Banderas de riesgo

| Bandera | Error final | Margen cuota |
|---------|-------------|--------------|
| VERDE   | ≤ 12.0 pp   | +0%          |
| AMARILLO| ≤ 20.0 pp   | +2.5%        |
| ROJO    | > 20.0 pp   | +5.0%        |

---

## Tests

```bash
pytest pruebas/ -v
pytest pruebas/test_propiedades.py -v   # Hypothesis (~3000 ejemplos)
```

---

## Licencia

Uso interno. Todos los derechos reservados.
