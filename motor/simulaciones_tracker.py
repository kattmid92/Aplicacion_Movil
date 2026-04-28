"""
Tracker persistente de ejecuciones/simulaciones.

Guarda corridas en SQLite para mostrar:
- cantidad total
- estado actual (en proceso/completada/fallida)
- progreso (%)
- resultados y eventos por ejecución
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any


DB_PATH = Path("datos/simulaciones.db")


def _ahora_utc() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _to_json(data: Any | None) -> str | None:
    if data is None:
        return None
    try:
        return json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    except Exception:
        return json.dumps({"_error": "no_serializable"}, ensure_ascii=False)


def _to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ejecuciones (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                tipo TEXT NOT NULL,
                nombre TEXT,
                estado TEXT NOT NULL,
                progreso INTEGER NOT NULL DEFAULT 0,
                inicio_utc TEXT NOT NULL,
                fin_utc TEXT,
                duracion_s REAL,
                parametros_json TEXT,
                resultado_json TEXT,
                error TEXT,
                mensaje TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS eventos_ejecucion (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ejecucion_id INTEGER NOT NULL,
                ts_utc TEXT NOT NULL,
                progreso INTEGER,
                estado TEXT,
                mensaje TEXT,
                detalle_json TEXT,
                FOREIGN KEY(ejecucion_id) REFERENCES ejecuciones(id)
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ejecuciones_estado ON ejecuciones(estado)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_ejecuciones_tipo ON ejecuciones(tipo)"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_eventos_ejecucion_id ON eventos_ejecucion(ejecucion_id)"
        )
        conn.commit()


def crear_ejecucion(
    tipo: str,
    nombre: str | None = None,
    parametros: dict[str, Any] | None = None,
) -> int:
    init_db()
    ahora = _ahora_utc()
    with _connect() as conn:
        cur = conn.execute(
            """
            INSERT INTO ejecuciones (
                tipo, nombre, estado, progreso, inicio_utc, parametros_json, mensaje
            ) VALUES (?, ?, 'en_proceso', 0, ?, ?, ?)
            """,
            (tipo, nombre, ahora, _to_json(parametros), "Iniciada"),
        )
        ejecucion_id = int(cur.lastrowid)
        conn.execute(
            """
            INSERT INTO eventos_ejecucion (
                ejecucion_id, ts_utc, progreso, estado, mensaje, detalle_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (ejecucion_id, ahora, 0, "en_proceso", "Iniciada", _to_json(parametros)),
        )
        conn.commit()
        return ejecucion_id


def actualizar_ejecucion(
    ejecucion_id: int,
    *,
    progreso: int | None = None,
    estado: str | None = None,
    mensaje: str | None = None,
    detalle: dict[str, Any] | None = None,
    resultado: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    init_db()
    now = _ahora_utc()

    with _connect() as conn:
        row = conn.execute(
            "SELECT inicio_utc, progreso, estado FROM ejecuciones WHERE id = ?",
            (ejecucion_id,),
        ).fetchone()
        if not row:
            return

        progreso_final = row["progreso"] if progreso is None else max(0, min(int(progreso), 100))
        estado_final = row["estado"] if estado is None else estado

        fin_utc = None
        duracion_s = None
        if estado_final in ("completada", "fallida", "cancelada"):
            fin_utc = now
            try:
                t0 = datetime.fromisoformat(str(row["inicio_utc"]).replace("Z", ""))
                t1 = datetime.fromisoformat(now.replace("Z", ""))
                duracion_s = max((t1 - t0).total_seconds(), 0.0)
            except Exception:
                duracion_s = None

        conn.execute(
            """
            UPDATE ejecuciones
            SET progreso = ?,
                estado = ?,
                fin_utc = COALESCE(?, fin_utc),
                duracion_s = COALESCE(?, duracion_s),
                resultado_json = COALESCE(?, resultado_json),
                error = COALESCE(?, error),
                mensaje = COALESCE(?, mensaje)
            WHERE id = ?
            """,
            (
                progreso_final,
                estado_final,
                fin_utc,
                duracion_s,
                _to_json(resultado),
                error,
                mensaje,
                ejecucion_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO eventos_ejecucion (
                ejecucion_id, ts_utc, progreso, estado, mensaje, detalle_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                ejecucion_id,
                now,
                progreso_final,
                estado_final,
                mensaje,
                _to_json(detalle),
            ),
        )
        conn.commit()


def finalizar_ejecucion(
    ejecucion_id: int,
    *,
    estado: str = "completada",
    mensaje: str | None = None,
    resultado: dict[str, Any] | None = None,
    error: str | None = None,
) -> None:
    progreso_final = 100 if estado == "completada" else None
    actualizar_ejecucion(
        ejecucion_id,
        progreso=progreso_final,
        estado=estado,
        mensaje=mensaje,
        resultado=resultado,
        error=error,
    )


def obtener_resumen() -> dict[str, int]:
    init_db()
    with _connect() as conn:
        total = int(conn.execute("SELECT COUNT(*) AS n FROM ejecuciones").fetchone()["n"])
        en_proceso = int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM ejecuciones WHERE estado = 'en_proceso'"
            ).fetchone()["n"]
        )
        completadas = int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM ejecuciones WHERE estado = 'completada'"
            ).fetchone()["n"]
        )
        fallidas = int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM ejecuciones WHERE estado = 'fallida'"
            ).fetchone()["n"]
        )
        hoy = datetime.utcnow().date().isoformat()
        hoy_count = int(
            conn.execute(
                "SELECT COUNT(*) AS n FROM ejecuciones WHERE substr(inicio_utc, 1, 10) = ?",
                (hoy,),
            ).fetchone()["n"]
        )
    return {
        "total": total,
        "en_proceso": en_proceso,
        "completadas": completadas,
        "fallidas": fallidas,
        "hoy": hoy_count,
    }


def listar_ejecuciones(
    *,
    limit: int = 300,
    tipo: str | None = None,
    estado: str | None = None,
) -> list[dict[str, Any]]:
    init_db()
    filtros = []
    valores: list[Any] = []
    if tipo:
        filtros.append("tipo = ?")
        valores.append(tipo)
    if estado:
        filtros.append("estado = ?")
        valores.append(estado)

    where_sql = f"WHERE {' AND '.join(filtros)}" if filtros else ""
    sql = f"""
        SELECT *
        FROM ejecuciones
        {where_sql}
        ORDER BY id DESC
        LIMIT ?
    """
    valores.append(max(1, int(limit)))

    with _connect() as conn:
        rows = conn.execute(sql, tuple(valores)).fetchall()
    return [dict(r) for r in rows]


def obtener_ejecucion(ejecucion_id: int) -> dict[str, Any] | None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM ejecuciones WHERE id = ?",
            (ejecucion_id,),
        ).fetchone()
    return _to_dict(row)


def obtener_eventos(ejecucion_id: int, *, limit: int = 200) -> list[dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM eventos_ejecucion
            WHERE ejecucion_id = ?
            ORDER BY id ASC
            LIMIT ?
            """,
            (ejecucion_id, max(1, int(limit))),
        ).fetchall()
    return [dict(r) for r in rows]
