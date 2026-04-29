# CONTEXT: Sistema Probabilístico Fútbol
Actualizado: 2026-04-29

## Stack
- **Lenguaje**: Python 3.11+
- **Modelo base**: Dixon-Coles MLE con decay temporal (half-life=365d)
- **Ensemble**: DC 70% + Poisson 30% → XGBoost 25% blend
- **ML**: XGBoost standalone (30 features, entrenado sobre CSVs históricos)
- **Datos**: football-data.co.uk (CSV), Understat, FBref, ESPN API, API-Football
- **Deploy**: Streamlit (local)

## Estructura del Proyecto
```
01.Probabilidad_futbol/
├── motor/                        ← módulos del modelo predictivo
│   ├── predictor_avanzado.py     ← PIPELINE PRINCIPAL (22 capas)
│   ├── inplay.py                 ← modelo en vivo Poisson + HT
│   ├── modelo_ht.py              ← HT→FT tabla de transición (NUEVO)
│   ├── over_under_market.py      ← blend over/under con mercado (NUEVO)
│   ├── optimizador_ensemble.py   ← grid search pesos ensemble (NUEVO)
│   ├── corners.py                ← xG proxy desde córners (NUEVO)
│   ├── halftime.py               ← factor HT para lambdas (NUEVO)
│   ├── racha_especifica.py       ← forma local vs visitante (NUEVO)
│   ├── validacion_temporal.py    ← walk-forward validation (NUEVO)
│   ├── importancia_jugadores.py  ← factor ausencias/alineaciones (NUEVO)
│   ├── estimador_xg.py           ← xG Understat + FBref fallback
│   ├── xgb_standalone.py         ← XGBoost 18 features
│   ├── forma_reciente.py         ← forma ELO-ponderada
│   ├── descanso.py               ← fatiga/días de descanso
│   ├── h2h.py                    ← historial H2H
│   ├── arbitro.py                ← factor árbitro
│   ├── ventaja_local_equipo.py   ← ventaja local específica
│   ├── altitud.py                ← penalidad altitud visitante
│   ├── calibrador_liga.py        ← temperature scaling por grupo liga
│   ├── calibrador_global.py      ← temperature scaling global
│   ├── xg_csv.py                 ← xG proxy HST/AST desde CSV
│   └── elo.py                    ← ratings ELO por equipo
├── scrapers/
│   ├── clima.py                  ← Open-Meteo (lluvia/viento)
│   ├── tabla_espn.py             ← posiciones/motivación ESPN
│   ├── understat.py              ← xG Understat scraper
│   └── fbref.py                  ← xG FBref scraper
├── datos/
│   ├── historicos/               ← datos cerrados hasta 2025-12-31
│   ├── incremental/2026/         ← datos vivos del año actual
│   ├── cache/                    ← cache temporal regenerable
│   ├── procesados/               ← datasets consolidados
│   ├── modelos/                  ← modelos entrenados pesados
│   ├── reportes/                 ← backtest, validación, métricas
│   ├── parametros_dixon_coles.json
│   ├── parametros_poisson.json
│   ├── modelo_ht.pkl             ← tabla HT→FT entrenada
│   ├── pesos_ensemble.json       ← pesos optimizados
│   ├── xgb_standalone.pkl        ← modelo XGBoost entrenado
│   └── validacion_temporal.json  ← métricas walk-forward
├── scripts/
│   ├── datos/
│   │   ├── actualizar_fixtures_restantes.py  ← scraper + predicciones
│   │   └── descargar_y_entrenar.py           ← pipeline entrenamiento (10 fases)
│   ├── diagnostico/
│   └── windows/
```

## Estado Actual — Capas activas en predictor_avanzado.py
- [x] Paso 1:  Dixon-Coles MLE (581 equipos, decay 365d) → lambdas base
- [x] Paso 2:  Forma reciente ELO-ponderada (±9%)
- [x] Paso 2b: xG Understat (top 5 europeas, blend 30%)
- [x] Paso 2c: Fatiga/descanso (±9%)
- [x] Paso 2d: Alineaciones ESPN (scraper_alineaciones)
- [x] Paso 2e: xG CSV proxy HST/AST (blend 25%)
- [x] Paso 2e2: Córners proxy HC/AC (blend 10%)
- [x] Paso 2e3: Forma específica local/visitante (racha_especifica)
- [x] Paso 2e4: Halftime factor (±5% sobre lambdas)
- [x] Paso 2e5: Importancia jugadores (factor ausencias)
- [x] Paso 2f: Factor árbitro (over_rate/home_bias)
- [x] Paso 2g: Ventaja local específica por equipo
- [x] Paso 2h: Altitud (visitante -8%/1000m sobre 1800m)
- [x] Paso 2i: Clima Open-Meteo (lluvia/viento)
- [x] Paso 3:  Matriz Dixon-Coles con corrección rho
- [x] Paso 4:  Ensemble DC + Poisson bivariado (70/30)
- [x] Paso 4b: Blend XGBoost standalone (75/25)
- [x] Paso 5:  Blend cuotas de mercado (38%)
- [x] Paso 5b: Ajuste H2H (±5%, mín. 3 partidos)
- [x] Paso 5c: Motivación tabla ESPN
- [x] Paso 6:  Calibración por grupo de liga (temperature scaling)
- [x] Paso 6b: Over/Under blend mercado (B365>2.5/Avg>2.5, 45%)
- [x] Paso 6c: Top 5 scores más probables exportados
- [x] Paso 7:  Nivel de confianza

## Pipeline de Entrenamiento (`scripts/datos/descargar_y_entrenar.py`) — 10 Fases
- [x] FASE 1:  Descarga CSVs football-data.co.uk (8 ligas, 2016-2026)
- [x] FASE 1B: Understat xG (top 5 europeas)
- [x] FASE 1C: FBref xG (Championship, Eredivisie, Primeira Liga, etc.)
- [x] FASE 1D: Tablas ESPN (posiciones actuales, 18 ligas)
- [x] FASE 2:  Carga y unificación de datos
- [x] FASE 3:  Dixon-Coles MLE con decay temporal
- [x] FASE 4:  Poisson Bivariado
- [x] FASE 5:  Calibrador global de temperatura
- [x] FASE 6:  XGBoost standalone (30 features, 80/20 train/test)
- [x] FASE 7:  Calibrador por grupo de liga
- [x] FASE 8:  Validación temporal (walk-forward, 8 ventanas 90d)
- [x] FASE 9:  Modelo HT→FT (tabla de transición Half-Time)
- [x] FASE 10: Optimizador de pesos ensemble (grid search log-loss)

## Detalles Técnicos Clave

### XGBoost (18 features)
```python
[elo_l, elo_v, elo_diff,       # ELO
 forma_l, forma_v,              # forma reciente
 h2h_n, h2h_dom,               # H2H
 fd_l, fd_v,                   # descanso
 xg_l, xg_v,                   # xG proxy HST*0.32
 vl,                            # ventaja local específica
 hy_avg, ay_avg,               # tarjetas amarillas
 hr_avg, ar_avg,               # tarjetas rojas
 hf_avg, af_avg]               # faltas
```
- Sin data leakage: training usa `_build_features_csv()` (valores CSV estáticos)
- Inferencia usa `_build_features_partido()` (módulos live)

### Modelo HT→FT (modelo_ht.py)
- Clave: `"H_+1"`, `"D_+0"`, `"A_-1"` (HTR + diff goles clamped ±2)
- Blend: 70% tabla histórica + 30% Poisson segunda parte
- Mínimo 30 muestras por celda
- Usado en `inplay.py` cuando `estado_detalle == "Half Time"`

### Over/Under market blend (over_under_market.py)
- `blend_over25_mercado(over25_modelo, cuota_over25, cuota_under25, peso=0.45)`
- Elimina margen de la casa antes de blendear
- `ajustar_btts(btts, local, visitante, peso=0.30)` → media geométrica tasas históricas

### Optimizador ensemble (optimizador_ensemble.py)
- Grid search: `w_poi×w_xgb×w_xg_csv×w_xg_und` = 4×4×3×3 = 144 combos
- Objetivo: minimizar log-loss en últimos 365 días de histórico
- Resultado guardado en `datos/pesos_ensemble.json`
- `cargar_pesos()` retorna defaults si no se ha optimizado aún

### `scripts/datos/actualizar_fixtures_restantes.py`
- Fuentes: ESPN + football-data.co.uk + API-Football cache local
- Extrae: `arbitro`, `ciudad`, `fecha_utc`, `cuota_over25`, `cuota_under25`
- Llama predictor con todos los kwargs nuevos
- In-play: si `estado=="vivo"` sobreescribe probs con `predecir_inplay()`
- Guarda `top_scores` (lista de 5 marcadores más probables) en cada partido

## Métricas Actuales (aproximadas, post-entrenamiento)
- Accuracy 1X2 (histórico 5 ligas europeas): ~59%
- Calibración: temperature scaling por grupo (top5 T=0.90, europa_sec T=0.95)
- XGBoost accuracy test: ~59% (mejor que random 33%, peor que mercado ~60%)

## Próximas Mejoras Posibles (con datos actuales)

### Alta prioridad / fácil implementación
1. **Calibración isotónica por posición HT** — el modelo HT ya existe; añadir
   ajuste Platt scaling por celda para calibrar mejor las probabilidades
2. **Racha de clean sheets** — añadir factor "no concede goles" al lambda defensivo
   (leer FTHG/FTAG y calcular `cs_rate` por equipo)
3. **Goles en últimos N minutos** — penalizar/bonificar equipos que suelen marcar
   tarde (leer si está disponible, o aproximar con FTHG vs HTHG)
4. **ELO por liga** — el ELO actual es global; separar por liga mejoraría
   la discriminación para equipos recién ascendidos/descendidos

### Media prioridad
5. **Poisson bivariado correlacionado (Frank Copula)** — mejorar la correlación
   entre goles local/visitante más allá del rho de Dixon-Coles
6. **Mercado Asian Handicap** — usar AHH/AHA de football-data como señal
   adicional (más eficiente que 1X2 para over/under)
7. **Expected Points (xPts)** — calcular xPts de cada equipo en lugar de puntos
   reales para la forma reciente (menos ruidoso)
8. **Scraper de lesiones** — ESPN tiene sección de injuries; añadir a
   importancia_jugadores.py como fuente adicional

### Largo plazo / requiere datos nuevos
9. **Modelo de goles por tiempo** — distribución no homogénea a lo largo del
   partido (más goles 75-90 min), mejoraría el modelo inplay
10. **Apuestas value betting automático** — calcular EV sistemáticamente y
    exportar señales a CSV/dashboard

## Archivos Clave para la Próxima Sesión

Si quieres continuar mejorando el modelo:
- `motor/predictor_avanzado.py` — pipeline principal, añadir capas aquí
- `motor/racha_especifica.py` — añadir clean sheets o racha de goles
- `motor/xgb_standalone.py` — añadir features al vector de 18
- `scripts/datos/descargar_y_entrenar.py` — añadir fases de entrenamiento nuevas

Si quieres mejorar el scraping/datos:
- `scrapers/` — añadir scrapers nuevos
- `scripts/datos/actualizar_fixtures_restantes.py` — integrar nuevas fuentes de datos

## Comandos Útiles
```bash
# Reentrenar todo el modelo desde cero (~15-20 min)
python scripts/datos/descargar_y_entrenar.py

# Actualizar fixtures de los próximos 7 días
python scripts/datos/actualizar_fixtures_restantes.py --hasta 2026-05-05

# Test rápido del predictor
python -c "from motor.predictor_avanzado import predecir; print(predecir('Premier League (Inglaterra)', 'Arsenal', 'Chelsea', 1.80, 3.60, 4.50))"
```

## Última Sesión (2026-04-29)
**Completado (v4.1 + v4.2):**
- XGBoost ampliado de 22 a 30 features (pos_tabla, diff_puntos, clean_sheet_rate, over25_rate, goles_avg)
- Walk-forward validation → accuracy 59.35% (+5.35pp)
- xPts (Expected Points) integrado en forma_reciente con simulación Poisson 10k
- Asian Handicap como señal adicional en predictor_avanzado (paso 5d)
- Scraper de lesiones ESPN + integración en importancia_jugadores
- xG estimativo corregido (no circular): usa goles reales como ancla + tiros
- Calibración isotónica HT por celda con IsotonicRegression
- Value picks page en dashboard Streamlit (EV > 3%)
- ELO por liga verificado (ya implementado con fallback global)
- Poisson no-homogéneo para in-play (6 franjas: 13.8%-21.7%)
- Hiperparámetros XGBoost optimizados con RandomizedSearch
- Stacking ensemble meta-learner (LogisticRegression) creado
- CONTEXT.md actualizado a v4.2

**Accuracy:** ~59% walk-forward (techo mercado ~60-62%)

## Sesión anterior (2026-04-28)
**Completado:**
- Wiring de 3 módulos desconectados: `inplay.py` ← `modelo_ht.py`, `estimador_xg.py` ← FBref, `predictor_avanzado.py` ← nuevos parámetros
- 5 módulos nuevos creados: `corners.py`, `halftime.py`, `racha_especifica.py`, `validacion_temporal.py`, `importancia_jugadores.py`
- 4 mejoras finales: `over_under_market.py`, `modelo_ht.py`, `optimizador_ensemble.py`, tarjetas/faltas en XGBoost, export top_scores
- Bugs corregidos: XGBoost data leakage, calibrador_liga interface mismatch, return dict mismatch
- `top_scores` guardado en JSON/CSV de fixtures
- FASE 9 (modelo_ht) + FASE 10 (optimizador) añadidas a `scripts/datos/descargar_y_entrenar.py`
- `recargar_parametros()` extendido para limpiar todos los caches (16 módulos)

**Todo verificado:** 12/12 módulos importan OK, sintaxis AST válida en todos los archivos
