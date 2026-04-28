"""
Paquete motor del Sistema Probabilístico de Fútbol v3.0.

Contiene todos los módulos del núcleo del sistema:
- Base de datos y Feature Store
- Pipeline ETL e ingeniería de características
- Modelos estadísticos (Dixon-Coles, Poisson Bivariado, Modelo B bayesiano)
- Ensemble por Bayesian Model Averaging (BMA)
- Monte Carlo adaptativo para estimación de mercados
- Calibración por liga y mercado
- Motor de riesgo (banderas G/Y/R)
- Motor de pricing y cuotas
- Detección de deriva (drift)
- Alertas push (Slack/Telegram)
- Backtest walk-forward con bootstrap
- Simulador what-if
"""
