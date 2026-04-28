"""
asistente_ia.py — Módulo de Asistente IA powered by OpenAI (GPT-4o)

Integra la IA con todos los datos del sistema FutbolIA:
  - Probabilidades de los 3 modelos (Dixon-Coles, Poisson, Bayesiano)
  - Pesos del ensemble BMA
  - Estadísticas históricas
  - Métricas de confianza

Funciones principales:
  - analizar_partido()   → Análisis pre-partido completo
  - consejo_apuesta()    → Consejo sobre mercados específicos
  - comparar_equipos()   → Comparación profunda entre dos equipos
  - resumen_diario()     → Resumen de todos los partidos del día
  - chat_libre()         → Chat libre con contexto del sistema
"""

from __future__ import annotations
import httpx
from typing import Optional
from motor.credenciales import openai_api_key, openai_model

# ── Configuración OpenAI ────────────────────────────────────────────
OPENAI_API_KEY = openai_api_key()
OPENAI_MODEL   = openai_model("gpt-4.1-mini")
OPENAI_URL     = "https://api.openai.com/v1/chat/completions"
# ────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """Eres FutbolIA Analyst, un analista experto de fútbol integrado en el sistema FutbolIA.

Tienes acceso a predicciones generadas por 3 modelos matemáticos:
- Dixon-Coles: especialista en resultados bajos (0-0, 1-0, 1-1)
- Poisson Bivariado: predice goles de cada equipo por separado
- Modelo Bayesiano: incorpora incertidumbre real en cada predicción

Reglas:
1. Basas TODO en los datos que se te proporcionan, nunca inventas estadísticas
2. Eres honesto sobre la incertidumbre — si los modelos no coinciden, lo dices
3. Das siempre un CONSEJO CLARO al final
4. Usas lenguaje directo, sin jerga técnica innecesaria
5. Incluyes siempre advertencia breve de juego responsable

Responde siempre en español. Usa formato Markdown (negritas, listas)."""


def _llamar_gpt(mensajes: list[dict], max_tokens: int = 1200) -> str:
    """Llama a la API de OpenAI y devuelve el texto de respuesta."""
    if not OPENAI_API_KEY:
        return (
            "⚠️ **API de OpenAI no configurada.**\n\n"
            "Para activar el asistente:\n"
            "1. Ve a https://platform.openai.com/api-keys\n"
            "2. Crea una API key\n"
            "3. Guárdala en `.env` como `OPENAI_API_KEY=sk-...`"
        )
    try:
        r = httpx.post(
            OPENAI_URL,
            headers={
                "Authorization": f"Bearer {OPENAI_API_KEY}",
                "Content-Type":  "application/json",
            },
            json={
                "model":      OPENAI_MODEL,
                "max_tokens": max_tokens,
                "messages":   [{"role": "system", "content": SYSTEM_PROMPT}] + mensajes,
            },
            timeout=30,
        )
        data = r.json()
        if "choices" in data:
            return data["choices"][0]["message"]["content"]
        elif "error" in data:
            return f"❌ Error API OpenAI: {data['error'].get('message', 'desconocido')}"
        return "❌ Respuesta inesperada de la API"
    except Exception as e:
        return f"❌ Error de conexión con OpenAI: {e}"


def _fmt_pct(v: float) -> str:
    return f"{v * 100:.1f}%"


def _contexto_partido(local: str, visitante: str, pred: dict) -> str:
    """Construye el bloque de contexto para el prompt."""
    pl   = pred.get("prob_local",     pred.get("pl",     0.40))
    pe   = pred.get("prob_empate",    pred.get("pe",     0.28))
    pv   = pred.get("prob_visitante", pred.get("pv",     0.32))
    o25  = pred.get("over_2_5",       pred.get("over25", 0.55))
    btts = pred.get("btts",           0.50)
    ll   = pred.get("lambda_local",    1.5)
    lv   = pred.get("lambda_visitante",1.2)
    conf = pred.get("confianza",      "media")
    pesos = pred.get("pesos_modelos", {
        "dixon_coles": 0.40, "poisson_bivariado": 0.35, "modelo_b": 0.25
    })
    riesgo = pred.get("riesgo_modelo", 4.0)

    return f"""
**Partido:** {local} vs {visitante}

**Probabilidades (Ensemble BMA):**
- Victoria {local}: {_fmt_pct(pl)}
- Empate: {_fmt_pct(pe)}
- Victoria {visitante}: {_fmt_pct(pv)}

**Mercados de goles:**
- Over 2.5: {_fmt_pct(o25)}
- Ambos marcan (BTTS): {_fmt_pct(btts)}
- Goles esperados {local}: {ll:.2f}
- Goles esperados {visitante}: {lv:.2f}

**Metadata del modelo:**
- Confianza: {conf.upper()}
- Riesgo (desacuerdo modelos): {riesgo:.1f} pp
- Pesos ensemble: Dixon-Coles {pesos.get('dixon_coles',0.40):.0%} | Poisson {pesos.get('poisson_bivariado',0.35):.0%} | Bayesiano {pesos.get('modelo_b',0.25):.0%}
"""


# ══════════════════════════════════════════════════════════════════════
# FUNCIONES PRINCIPALES
# ══════════════════════════════════════════════════════════════════════

def analizar_partido(local: str, visitante: str, liga: str,
                     prediccion: dict, historial: Optional[dict] = None) -> str:
    """Análisis pre-partido completo con los datos del modelo."""
    ctx = _contexto_partido(local, visitante, prediccion)
    hist_txt = ""
    if historial:
        hl = historial.get("victorias_local", 0)
        he = historial.get("empates", 0)
        hv = historial.get("victorias_visitante", 0)
        tot = hl + he + hv
        if tot > 0:
            hist_txt = (f"\n**Historial reciente ({tot} partidos):**\n"
                        f"- Victorias {local}: {hl} ({hl/tot*100:.0f}%)\n"
                        f"- Empates: {he} ({he/tot*100:.0f}%)\n"
                        f"- Victorias {visitante}: {hv} ({hv/tot*100:.0f}%)\n")

    prompt = f"""Analiza este partido de {liga}:
{ctx}{hist_txt}
Proporciona en este orden:
1. **Análisis de probabilidades** — ¿qué dicen los modelos? ¿hay consenso o discrepancia?
2. **Factor clave** — el aspecto más determinante del partido
3. **Mercado recomendado** — cuál tiene mejor relación probabilidad/riesgo y por qué
4. **Riesgo a considerar** — qué podría cambiar el resultado

Máximo 300 palabras. Conciso y directo."""

    return _llamar_gpt([{"role": "user", "content": prompt}])


def consejo_apuesta(local: str, visitante: str, liga: str,
                    prediccion: dict,
                    mercados_deseados: Optional[list[str]] = None) -> str:
    """Consejo específico sobre mercados con análisis de valor."""
    ctx = _contexto_partido(local, visitante, prediccion)
    pl  = prediccion.get("prob_local", 0.40)
    pe  = prediccion.get("prob_empate", 0.28)
    pv  = prediccion.get("prob_visitante", 0.32)

    cuota_l = round(1/pl, 2) if pl > 0 else "—"
    cuota_e = round(1/pe, 2) if pe > 0 else "—"
    cuota_v = round(1/pv, 2) if pv > 0 else "—"

    extra = ""
    if mercados_deseados:
        extra = f"\nEl usuario pregunta específicamente por: {', '.join(mercados_deseados)}\n"

    prompt = f"""Da consejos de apuesta para {local} vs {visitante} ({liga}):
{ctx}
**Cuotas justas implícitas** (sin margen de casa):
- {local}: {cuota_l} | Empate: {cuota_e} | {visitante}: {cuota_v}
{extra}
Analiza:
1. **✅ Mejor apuesta** del partido y razón
2. **❌ Apuesta a evitar** y razón
3. **💡 Combinación inteligente** si aplica (ej: Over 2.5 + local)
4. **Confianza general**: alta / media / baja + explicación breve

⚠️ Añade advertencia de juego responsable al final. Máx 280 palabras."""

    return _llamar_gpt([{"role": "user", "content": prompt}])


def comparar_equipos(equipo_a: str, equipo_b: str, liga: str,
                     stats_a: dict, stats_b: dict, prediccion: dict) -> str:
    """Comparación profunda entre dos equipos."""
    ctx = _contexto_partido(equipo_a, equipo_b, prediccion)

    def _stats_txt(nombre: str, s: dict) -> str:
        if not s:
            return f"\n**{nombre}:** Sin datos históricos disponibles"
        return (f"\n**{nombre}:**\n"
                f"- Goles a favor (prom): {s.get('goles_favor', s.get('gf', 'N/D'))}\n"
                f"- Goles en contra (prom): {s.get('goles_contra', s.get('gc', 'N/D'))}\n"
                f"- Victorias recientes: {s.get('victorias', s.get('wins', 'N/D'))}\n"
                f"- Racha actual: {s.get('racha', 'N/D')}\n"
                f"- xG estimado: {s.get('xg', 'N/D')}")

    prompt = f"""Compara en profundidad estos dos equipos de {liga}:
{ctx}
{_stats_txt(equipo_a, stats_a)}
{_stats_txt(equipo_b, stats_b)}

Estructura tu respuesta así:
1. **Fortalezas de {equipo_a}** (2-3 puntos concretos)
2. **Fortalezas de {equipo_b}** (2-3 puntos concretos)
3. **Dónde se decide el partido** (aspecto táctico o estadístico clave)
4. **Veredicto** — quién tiene ventaja real y por qué
5. **Factor sorpresa** — algo que podría cambiar el análisis

Máximo 350 palabras. Sé analítico y específico."""

    return _llamar_gpt([{"role": "user", "content": prompt}], max_tokens=1400)


def resumen_diario(partidos: list[dict], fecha: str = "hoy") -> str:
    """Resumen inteligente de todos los partidos del día."""
    if not partidos:
        return "📅 No hay partidos programados para analizar hoy."

    lineas = []
    for p in partidos[:15]:
        local     = p.get("local", "?")
        visitante = p.get("visitante", "?")
        liga      = p.get("liga", "?")
        hora      = p.get("hora", "--:--")
        pl        = p.get("pl", p.get("prob_local", 0.4))
        pe        = p.get("pe", p.get("prob_empate", 0.28))
        pv        = p.get("pv", p.get("prob_visitante", 0.32))
        o25       = p.get("over25", p.get("over_2_5", 0.55))
        conf      = p.get("confianza", "media")
        lineas.append(
            f"[{hora}] {local} vs {visitante} ({liga}) | "
            f"1={_fmt_pct(pl)} X={_fmt_pct(pe)} 2={_fmt_pct(pv)} "
            f"O2.5={_fmt_pct(o25)} conf={conf}"
        )

    prompt = f"""Aquí están los partidos de {fecha} según el sistema FutbolIA:

{chr(10).join(lineas)}

Genera un resumen ejecutivo con:
1. **🔥 Partido del día** — el más atractivo y por qué
2. **📊 Tendencia del día** — ¿se esperan muchos goles? ¿resultados cerrados?
3. **✅ Top 3 apuestas del día** — los mercados con mejor relación confianza/valor
4. **⚠️ Partido a evitar** — el más impredecible o de baja confianza
5. **Resumen general** en 2-3 líneas

⚠️ Recuerda incluir advertencia de juego responsable. Máx 400 palabras."""

    return _llamar_gpt([{"role": "user", "content": prompt}], max_tokens=1500)


def chat_libre(historial_chat: list[dict], pregunta: str,
               contexto_partidos: Optional[list[dict]] = None) -> str:
    """
    Chat libre con memoria de conversación y contexto del sistema.
    historial_chat = lista de {"role": "user"/"assistant", "content": "..."}
    """
    ctx = ""
    if contexto_partidos:
        resumen = []
        for p in contexto_partidos[:8]:
            resumen.append(
                f"{p.get('local','?')} vs {p.get('visitante','?')} "
                f"({p.get('liga','?')}) — "
                f"1:{_fmt_pct(p.get('pl',0.4))} "
                f"X:{_fmt_pct(p.get('pe',0.28))} "
                f"2:{_fmt_pct(p.get('pv',0.32))}"
            )
        ctx = ("\n\n**Partidos disponibles en el sistema:**\n" +
               "\n".join(resumen) + "\n\n")

    mensajes = list(historial_chat)
    if ctx:
        mensajes = [{"role": "user", "content": ctx + "Tengo estas preguntas:"}] + mensajes
    mensajes.append({"role": "user", "content": pregunta})

    return _llamar_gpt(mensajes, max_tokens=1000)
