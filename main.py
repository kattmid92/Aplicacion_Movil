# -*- coding: utf-8 -*-
"""
Punto de entrada principal de la API REST del Sistema Probabilistico de Futbol.
"""

from __future__ import annotations

import calendar
import datetime

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse

app = FastAPI(
    title="Sistema Probabilistico de Futbol v4.0",
    description="API REST para predicciones probabilisticas de mercados de futbol",
    version="4.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


def _hoy_lima() -> datetime.date:
    return (datetime.datetime.utcnow() - datetime.timedelta(hours=5)).date()


def _limite_mes_actual(anio: int, mes: int) -> int:
    return calendar.monthrange(anio, mes)[1]


def _iterar_dias_mes(anio: int, mes: int):
    limite = _limite_mes_actual(anio, mes)
    return range(1, limite + 1)


def _fin_semana_iso(anio: int, semana_iso: int) -> tuple[datetime.date, datetime.date]:
    inicio = datetime.date.fromisocalendar(anio, semana_iso, 1)
    fin = inicio + datetime.timedelta(days=6)
    return inicio, fin


def _mapear_riesgo(confianza: str) -> tuple[str, str]:
    bandera = {"alta": "VERDE", "media": "AMARILLO", "baja": "ROJO"}.get(
        confianza.lower(),
        "AMARILLO",
    )
    descripcion = {
        "VERDE": "Alta confianza segun historico local y disponibilidad de mercado",
        "AMARILLO": "Confianza media con datos suficientes pero cobertura parcial",
        "ROJO": "Baja confianza por muestras limitadas o mercado incompleto",
    }[bandera]
    return bandera, descripcion


@app.get("/", response_class=JSONResponse)
async def raiz():
    return {
        "sistema": "Sistema Probabilistico de Futbol v4.0",
        "estado": "activo",
        "version": "4.0.0",
        "timestamp": datetime.datetime.utcnow().isoformat(),
        "endpoints": [
            "/salud",
            "/partidos/hoy",
            "/partidos/fecha/{fecha}",
            "/partidos/proximos",
            "/partidos/restantes",
            "/partidos/envivo",
            "/partidos/mes/{anio}/{mes}",
            "/partidos/semana/{anio}/{semana_iso}",
            "/prediccion/{partido_id}",
        ],
    }


@app.get("/salud", response_class=JSONResponse)
async def health_check():
    return {
        "estado": "saludable",
        "componentes": {
            "api": "ok",
            "base_datos": "pendiente",
            "modelos": "pendiente",
        },
        "timestamp": datetime.datetime.utcnow().isoformat(),
    }


@app.get("/partidos/hoy", response_class=JSONResponse)
async def partidos_hoy():
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        hoy = _hoy_lima().isoformat()
        partidos = cargar_fixtures_restantes(desde=hoy, hasta=hoy)
        return {"fecha": hoy, "total": len(partidos), "partidos": partidos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener partidos: {e}")


@app.get("/partidos/fecha/{fecha}", response_class=JSONResponse)
async def partidos_por_fecha(fecha: str):
    try:
        datetime.date.fromisoformat(fecha)
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha invalido. Usar YYYY-MM-DD")

    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        partidos = cargar_fixtures_restantes(desde=fecha, hasta=fecha)
        return {"fecha": fecha, "total": len(partidos), "partidos": partidos}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener partidos: {e}")


@app.get("/partidos/proximos", response_class=JSONResponse)
async def partidos_proximos(dias: int = 8):
    if dias < 1 or dias > 60:
        raise HTTPException(status_code=400, detail="dias debe estar entre 1 y 60")
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        hoy = _hoy_lima()
        hasta = (hoy + datetime.timedelta(days=dias - 1)).isoformat()
        partidos = cargar_fixtures_restantes(desde=hoy.isoformat(), hasta=hasta)
        return {
            "generado_en": datetime.datetime.utcnow().isoformat(),
            "dias": dias,
            "total": len(partidos),
            "partidos": partidos,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo proximos partidos: {e}")


@app.get("/partidos/restantes", response_class=JSONResponse)
async def partidos_restantes(
    liga: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    limite: int = 5000,
):
    for nombre, valor in {"desde": desde, "hasta": hasta}.items():
        if valor:
            try:
                datetime.date.fromisoformat(valor)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"{nombre} invalido. Usar YYYY-MM-DD",
                )
    if limite < 1 or limite > 5000:
        raise HTTPException(status_code=400, detail="limite debe estar entre 1 y 5000")

    try:
        from motor.fixtures_restantes import (
            cargar_fixtures_restantes,
            metadata_fixtures_restantes,
        )

        partidos = cargar_fixtures_restantes(
            liga=liga,
            desde=desde,
            hasta=hasta,
            limite=limite,
        )
        return {
            "metadata": metadata_fixtures_restantes(),
            "filtros": {
                "liga": liga,
                "desde": desde,
                "hasta": hasta,
                "limite": limite,
            },
            "total": len(partidos),
            "partidos": partidos,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo partidos restantes: {e}")


@app.get("/prediccion/{partido_id}", response_class=JSONResponse)
async def obtener_prediccion(partido_id: str):
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        todos = cargar_fixtures_restantes()
        partido = next(
            (p for p in todos if str(p.get("fixture_id", "") or p.get("id", "")) == partido_id),
            None,
        )
        if partido is None:
            raise HTTPException(status_code=404, detail="Fixture no encontrado en el scraper")

        bandera, descripcion = _mapear_riesgo(str(partido.get("confianza", "media")))
        over25 = float(partido.get("over25") or 0.5)

        return {
            "partido_id": partido_id,
            "modelo": str(partido.get("origen_prob", "scraper")),
            "estado_modelo": "operativo" if partido.get("pl") is not None else "sin_modelo",
            "timestamp": datetime.datetime.utcnow().isoformat(),
            "partido": {
                "liga": partido.get("liga"),
                "local": partido.get("local"),
                "visitante": partido.get("visitante"),
                "fecha": partido.get("fecha"),
                "hora": partido.get("hora"),
                "estado": partido.get("estado"),
                "minuto": partido.get("minuto"),
            },
            "mercados": {
                "1X2": {
                    "p_local": float(partido.get("pl") or 0.0),
                    "p_empate": float(partido.get("pe") or 0.0),
                    "p_visitante": float(partido.get("pv") or 0.0),
                    "cuota_1": float(partido.get("cuota_local") or 0.0),
                    "cuota_x": float(partido.get("cuota_empate") or 0.0),
                    "cuota_2": float(partido.get("cuota_visitante") or 0.0),
                },
                "over_under": {
                    "over_15": round(min(over25 + 0.18, 0.99), 3),
                    "over_25": over25,
                    "over_35": round(max(over25 - 0.18, 0.01), 3),
                },
                "btts": float(partido.get("btts") or 0.0),
            },
            "modelo_detalle": {
                "lambda_local": float(partido.get("lambda_local") or 0.0),
                "lambda_visitante": float(partido.get("lambda_visitante") or 0.0),
                "confianza": str(partido.get("confianza", "baja")),
                "origen_prob": str(partido.get("origen_prob", "scraper")),
            },
            "riesgo": {"bandera": bandera, "descripcion": descripcion},
            "cuotas_reales": bool(partido.get("cuotas_reales", False)),
            "nota": "Datos obtenidos via scraper (ESPN + Football-Data).",
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error en prediccion: {e}")


@app.get("/partidos/envivo", response_class=JSONResponse)
async def partidos_en_vivo():
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        todos = cargar_fixtures_restantes()
        partidos = [p for p in todos if str(p.get("estado", "")).lower() == "vivo"]
        return {
            "timestamp": datetime.datetime.utcnow().isoformat(),
            "total": len(partidos),
            "partidos": partidos,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {e}")


@app.get("/partidos/mes/{anio}/{mes}", response_class=JSONResponse)
async def partidos_del_mes(anio: int, mes: int):
    if mes < 1 or mes > 12:
        raise HTTPException(status_code=400, detail="mes debe estar entre 1 y 12")
    if anio < 1900:
        raise HTTPException(status_code=400, detail="anio invalido")

    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        limite_mes = _limite_mes_actual(anio, mes)
        desde = f"{anio}-{mes:02d}-01"
        hasta = f"{anio}-{mes:02d}-{limite_mes:02d}"
        partidos = cargar_fixtures_restantes(desde=desde, hasta=hasta)
        dias_encontrados = sorted({
            datetime.date.fromisoformat(str(p.get("fecha", ""))[:10]).day
            for p in partidos
            if p.get("fecha")
        })
        return {"anio": anio, "mes": mes, "dias_con_partidos": dias_encontrados}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {e}")


@app.get("/partidos/semana/{anio}/{semana_iso}", response_class=JSONResponse)
async def partidos_de_la_semana(anio: int, semana_iso: int):
    if semana_iso < 1 or semana_iso > 53:
        raise HTTPException(status_code=400, detail="semana_iso debe estar entre 1 y 53")
    if anio < 1900:
        raise HTTPException(status_code=400, detail="anio invalido")

    try:
        inicio, fin = _fin_semana_iso(anio, semana_iso)
    except ValueError:
        raise HTTPException(status_code=400, detail="anio o semana invalidos")

    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        partidos = cargar_fixtures_restantes(desde=inicio.isoformat(), hasta=fin.isoformat())
        dias_encontrados = sorted({
            datetime.date.fromisoformat(str(p.get("fecha", ""))[:10]).day
            for p in partidos
            if p.get("fecha")
        })
        return {
            "anio": anio,
            "semana_iso": semana_iso,
            "fecha_inicio": inicio.isoformat(),
            "fecha_fin": fin.isoformat(),
            "dias_con_partidos": dias_encontrados,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error: {e}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
