# -*- coding: utf-8 -*-
"""
Punto de entrada principal de la API REST del Sistema Probabilistico de Futbol.
"""

from __future__ import annotations

import base64
import calendar
import datetime
import hashlib
import hmac
import json
import os
from functools import lru_cache
from pathlib import Path

import yaml
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

app = FastAPI(
    title="Sistema Probabilistico de Futbol v4.0",
    description="API REST para predicciones probabilisticas de mercados de futbol",
    version="4.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)


def _ahora_utc() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _hoy_lima() -> datetime.date:
    return (_ahora_utc() - datetime.timedelta(hours=5)).date()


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


_bearer = HTTPBearer(auto_error=False)
_PASSWORD_ITERATIONS = 260_000


class RegistroInput(BaseModel):
    email: str
    password: str = Field(min_length=8)
    nombre: str | None = None


class LoginInput(BaseModel):
    email: str
    password: str


class BootstrapAdminInput(BaseModel):
    email: str | None = None
    password: str = Field(min_length=10)
    nombre: str | None = "Admin"
    bootstrap_key: str | None = None


class AdminPlanInput(BaseModel):
    plan: str
    meses: int = Field(default=1, ge=1, le=12)
    estado: str = "activa"
    proveedor: str | None = "manual"
    proveedor_ref: str | None = None


class SubscriptionCreateInput(BaseModel):
    plan: str = Field(default="monthly", pattern="^(monthly|yearly)$")


@lru_cache(maxsize=1)
def _cargar_config() -> dict:
    ruta = Path(__file__).parent / "config.yaml"
    with open(ruta, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def _producto_config() -> dict:
    return _cargar_config().get("producto", {})


def _beta_config() -> dict:
    beta = _producto_config().get("beta", {})
    return beta if isinstance(beta, dict) else {}


def _pagos_config() -> dict:
    pagos = _producto_config().get("pagos", {})
    return pagos if isinstance(pagos, dict) else {}


def _beta_acceso_total() -> bool:
    beta = _beta_config()
    return bool(beta.get("activo", False) and beta.get("acceso_total", False))


@lru_cache(maxsize=1)
def _fabrica_sesion():
    from motor.base_datos import crear_todas_tablas, obtener_motor, obtener_sesion

    config = _cargar_config()
    url = os.getenv("FUTBOLIA_DATABASE_URL") or os.getenv("DATABASE_URL")
    motor = obtener_motor(config, url=url)
    crear_todas_tablas(motor)
    return obtener_sesion(motor)


def _sesion_db():
    fabrica = _fabrica_sesion()
    sesion = fabrica()
    try:
        yield sesion
    finally:
        sesion.close()


def _normalizar_email(email: str) -> str:
    email_limpio = email.strip().lower()
    if "@" not in email_limpio or "." not in email_limpio.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=400, detail="Email invalido")
    return email_limpio


def _b64_url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64_url_decode(valor: str) -> bytes:
    padding = "=" * (-len(valor) % 4)
    return base64.urlsafe_b64decode((valor + padding).encode("ascii"))


def _hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PASSWORD_ITERATIONS,
    )
    return (
        f"pbkdf2_sha256${_PASSWORD_ITERATIONS}$"
        f"{_b64_url(salt)}${_b64_url(digest)}"
    )


def _verificar_password(password: str, password_hash: str) -> bool:
    try:
        algoritmo, iteraciones, salt_b64, digest_b64 = password_hash.split("$", 3)
        if algoritmo != "pbkdf2_sha256":
            return False
        salt = _b64_url_decode(salt_b64)
        digest_guardado = _b64_url_decode(digest_b64)
        digest = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode("utf-8"),
            salt,
            int(iteraciones),
        )
        return hmac.compare_digest(digest, digest_guardado)
    except Exception:
        return False


def _secreto_token() -> bytes:
    auth_cfg = _producto_config().get("auth", {})
    env_name = auth_cfg.get("secreto_env", "FUTBOLIA_SECRET_KEY")
    secreto = os.getenv(env_name) or "futbolia-dev-secret-change-me"
    return secreto.encode("utf-8")


def _crear_token(usuario) -> str:
    auth_cfg = _producto_config().get("auth", {})
    horas = int(auth_cfg.get("token_expira_horas", 720))
    ahora = int(_ahora_utc().timestamp())
    payload = {
        "sub": str(usuario.id),
        "rol": usuario.rol,
        "iat": ahora,
        "exp": ahora + horas * 3600,
    }
    raw = _b64_url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    firma = hmac.new(_secreto_token(), raw.encode("ascii"), hashlib.sha256).digest()
    return f"{raw}.{_b64_url(firma)}"


def _decodificar_token(token: str) -> dict:
    try:
        raw, firma_b64 = token.split(".", 1)
        firma = _b64_url_decode(firma_b64)
        firma_esperada = hmac.new(
            _secreto_token(),
            raw.encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(firma, firma_esperada):
            raise ValueError("firma invalida")
        payload = json.loads(_b64_url_decode(raw))
        if int(payload.get("exp", 0)) < int(_ahora_utc().timestamp()):
            raise ValueError("token expirado")
        return payload
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token invalido o expirado",
        )


def _timestamp_utc(valor: datetime.datetime) -> float:
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=datetime.timezone.utc)
    return valor.timestamp()


def _suscripcion_pro_activa(usuario):
    ahora = _ahora_utc().timestamp()
    activas = []
    for suscripcion in getattr(usuario, "suscripciones", []):
        if suscripcion.plan != "pro" or suscripcion.estado != "activa":
            continue
        if suscripcion.fecha_fin is None or _timestamp_utc(suscripcion.fecha_fin) >= ahora:
            activas.append(suscripcion)
    if not activas:
        return None
    return sorted(
        activas,
        key=lambda s: _timestamp_utc(s.fecha_fin) if s.fecha_fin else float("inf"),
        reverse=True,
    )[0]


def _plan_usuario(usuario) -> str:
    if usuario is not None and usuario.rol == "admin":
        return "admin"
    if _beta_acceso_total():
        return str(_beta_config().get("plan_publico", "pro"))
    if usuario is None:
        return "freemium"
    if usuario.rol == "pro" and _suscripcion_pro_activa(usuario):
        return "pro"
    return "freemium"


def _limites_plan(plan: str) -> dict:
    planes = _producto_config().get("planes", {})
    return planes.get(plan) or planes.get("freemium") or {
        "dias_futuro": 7,
        "limite_partidos": 40,
        "historico_dias": 30,
        "mercados": ["1X2", "over25", "btts"],
    }


def _acceso_plan(plan: str) -> dict:
    limites = _limites_plan(plan)
    return {
        "plan": plan,
        "dias_futuro": int(limites.get("dias_futuro", 7)),
        "limite_partidos": int(limites.get("limite_partidos", 40)),
        "historico_dias": int(limites.get("historico_dias", 30)),
        "mercados": list(limites.get("mercados", [])),
    }


def _recortar_partido(partido: dict, plan: str) -> dict:
    if plan in {"pro", "admin"}:
        return partido
    campos = [
        "fixture_id",
        "id",
        "liga",
        "local",
        "visitante",
        "fecha",
        "hora",
        "estado",
        "minuto",
        "pl",
        "pe",
        "pv",
        "over25",
        "btts",
        "confianza",
    ]
    return {campo: partido.get(campo) for campo in campos if campo in partido}


def _recortar_partidos(partidos: list[dict], plan: str) -> list[dict]:
    limite = int(_limites_plan(plan).get("limite_partidos", 40))
    return [_recortar_partido(partido, plan) for partido in partidos[:limite]]


def _validar_rango_futuro(fecha: datetime.date, plan: str) -> None:
    max_dias = int(_limites_plan(plan).get("dias_futuro", 7))
    limite = _hoy_lima() + datetime.timedelta(days=max_dias - 1)
    if fecha > limite:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Tu plan {plan} permite ver hasta {max_dias} dias hacia adelante",
        )


def _serializar_usuario(usuario) -> dict:
    plan = _plan_usuario(usuario)
    suscripcion = _suscripcion_pro_activa(usuario)
    return {
        "id": usuario.id,
        "email": usuario.email,
        "nombre": usuario.nombre,
        "rol": usuario.rol,
        "plan_activo": plan,
        "activo": usuario.activo,
        "suscripcion_pro_hasta": (
            suscripcion.fecha_fin.isoformat() if suscripcion and suscripcion.fecha_fin else None
        ),
        "creado_en": usuario.creado_en.isoformat() if usuario.creado_en else None,
        "ultimo_login_en": (
            usuario.ultimo_login_en.isoformat() if usuario.ultimo_login_en else None
        ),
    }


async def usuario_actual(
    credenciales: HTTPAuthorizationCredentials | None = Depends(_bearer),
    sesion=Depends(_sesion_db),
):
    if credenciales is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticacion requerida",
        )
    from motor.base_datos import Usuario

    payload = _decodificar_token(credenciales.credentials)
    usuario = sesion.get(Usuario, int(payload["sub"]))
    if usuario is None or not usuario.activo:
        raise HTTPException(status_code=401, detail="Usuario inactivo o inexistente")
    return usuario


async def usuario_opcional(
    credenciales: HTTPAuthorizationCredentials | None = Depends(_bearer),
    sesion=Depends(_sesion_db),
):
    if credenciales is None:
        return None
    from motor.base_datos import Usuario

    payload = _decodificar_token(credenciales.credentials)
    usuario = sesion.get(Usuario, int(payload["sub"]))
    if usuario is None or not usuario.activo:
        raise HTTPException(status_code=401, detail="Usuario inactivo o inexistente")
    return usuario


def _requiere_admin(usuario) -> None:
    if usuario.rol != "admin":
        raise HTTPException(status_code=403, detail="Permiso admin requerido")


@app.get("/", response_class=JSONResponse)
async def raiz():
    return {
        "sistema": "FutbolIA",
        "estado": "activo",
        "version": "4.0.0",
        "modo": "beta_abierta" if _beta_acceso_total() else "produccion",
        "timestamp": _ahora_utc().isoformat(),
        "endpoints": [
            "/salud",
            "/planes",
            "/auth/registro",
            "/auth/login",
            "/auth/bootstrap-admin",
            "/me",
            "/partidos/hoy",
            "/partidos/fecha/{fecha}",
            "/partidos/proximos",
            "/partidos/restantes",
            "/partidos/envivo",
            "/partidos/mes/{anio}/{mes}",
            "/partidos/semana/{anio}/{semana_iso}",
            "/prediccion/{partido_id}",
            "/admin/usuarios",
            "/admin/usuarios/{usuario_id}/plan",
        ],
    }


@app.get("/api/v1/health", response_class=JSONResponse)
@app.get("/salud", response_class=JSONResponse)
async def health_check():
    return {
        "estado": "saludable",
        "componentes": {
            "api": "ok",
            "base_datos": "pendiente",
            "modelos": "pendiente",
            "producto": "ok",
        },
        "timestamp": _ahora_utc().isoformat(),
    }


@app.get("/api/v1/planes", response_class=JSONResponse)
@app.get("/planes", response_class=JSONResponse)
async def planes_producto():
    pagos = _pagos_config()
    return {
        "modelo_comercial": "beta abierta con acceso completo" if _beta_acceso_total() else "freemium + pro mensual + admin",
        "pagos_activos": bool(pagos.get("activo", False)),
        "registro": "email_password",
        "planes": {
            plan: _acceso_plan(plan)
            for plan in ("freemium", "pro", "admin")
        },
        "nota": "FutbolIA entrega probabilidades educativas; no garantiza resultados.",
    }


@app.post("/api/v1/auth/register", response_class=JSONResponse)
@app.post("/auth/registro", response_class=JSONResponse)
async def registrar_usuario(payload: RegistroInput, sesion=Depends(_sesion_db)):
    from motor.base_datos import Suscripcion, Usuario

    email = _normalizar_email(payload.email)
    existente = sesion.query(Usuario).filter(Usuario.email == email).first()
    if existente:
        raise HTTPException(status_code=409, detail="Email ya registrado")

    usuario = Usuario(
        email=email,
        nombre=payload.nombre,
        password_hash=_hash_password(payload.password),
        rol="freemium",
        activo=True,
    )
    sesion.add(usuario)
    sesion.flush()
    sesion.add(Suscripcion(usuario_id=usuario.id, plan="freemium", estado="activa"))
    sesion.commit()
    sesion.refresh(usuario)
    return {
        "usuario": _serializar_usuario(usuario),
        "access_token": _crear_token(usuario),
        "token_type": "bearer",
    }


@app.post("/api/v1/auth/login", response_class=JSONResponse)
@app.post("/auth/login", response_class=JSONResponse)
async def login_usuario(payload: LoginInput, sesion=Depends(_sesion_db)):
    from motor.base_datos import Usuario

    email = _normalizar_email(payload.email)
    usuario = sesion.query(Usuario).filter(Usuario.email == email).first()
    if usuario is None or not _verificar_password(payload.password, usuario.password_hash):
        raise HTTPException(status_code=401, detail="Credenciales invalidas")
    if not usuario.activo:
        raise HTTPException(status_code=403, detail="Usuario inactivo")

    usuario.ultimo_login_en = _ahora_utc()
    sesion.commit()
    sesion.refresh(usuario)
    return {
        "usuario": _serializar_usuario(usuario),
        "access_token": _crear_token(usuario),
        "token_type": "bearer",
    }


@app.post("/api/v1/auth/bootstrap-admin", response_class=JSONResponse)
@app.post("/auth/bootstrap-admin", response_class=JSONResponse)
async def bootstrap_admin(payload: BootstrapAdminInput, sesion=Depends(_sesion_db)):
    from motor.base_datos import Suscripcion, Usuario

    if sesion.query(Usuario).filter(Usuario.rol == "admin").first():
        raise HTTPException(status_code=409, detail="Ya existe un admin")

    auth_cfg = _producto_config().get("auth", {})
    key_env = auth_cfg.get("bootstrap_key_env", "FUTBOLIA_BOOTSTRAP_KEY")
    key_requerida = os.getenv(key_env)
    if key_requerida and not hmac.compare_digest(payload.bootstrap_key or "", key_requerida):
        raise HTTPException(status_code=403, detail="Bootstrap key invalida")

    email = _normalizar_email(payload.email or auth_cfg.get("admin_email", "admin@futbolia.local"))
    usuario = Usuario(
        email=email,
        nombre=payload.nombre,
        password_hash=_hash_password(payload.password),
        rol="admin",
        activo=True,
    )
    sesion.add(usuario)
    sesion.flush()
    sesion.add(Suscripcion(usuario_id=usuario.id, plan="pro", estado="activa"))
    sesion.commit()
    sesion.refresh(usuario)
    return {
        "usuario": _serializar_usuario(usuario),
        "access_token": _crear_token(usuario),
        "token_type": "bearer",
    }


@app.get("/api/v1/me", response_class=JSONResponse)
@app.get("/me", response_class=JSONResponse)
async def obtener_mi_usuario(usuario=Depends(usuario_actual)):
    return {"usuario": _serializar_usuario(usuario), "acceso": _acceso_plan(_plan_usuario(usuario))}


@app.get("/admin/usuarios", response_class=JSONResponse)
async def listar_usuarios_admin(
    usuario=Depends(usuario_actual),
    sesion=Depends(_sesion_db),
):
    from motor.base_datos import Usuario

    _requiere_admin(usuario)
    usuarios = sesion.query(Usuario).order_by(Usuario.creado_en.desc()).limit(500).all()
    return {
        "total": len(usuarios),
        "usuarios": [_serializar_usuario(item) for item in usuarios],
    }


@app.patch("/admin/usuarios/{usuario_id}/plan", response_class=JSONResponse)
async def actualizar_plan_usuario(
    usuario_id: int,
    payload: AdminPlanInput,
    usuario=Depends(usuario_actual),
    sesion=Depends(_sesion_db),
):
    from motor.base_datos import Suscripcion, Usuario

    _requiere_admin(usuario)
    if payload.plan not in {"freemium", "pro"}:
        raise HTTPException(status_code=400, detail="plan debe ser freemium o pro")
    if payload.estado not in {"activa", "pendiente", "cancelada", "vencida"}:
        raise HTTPException(status_code=400, detail="estado de suscripcion invalido")

    objetivo = sesion.get(Usuario, usuario_id)
    if objetivo is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if objetivo.rol == "admin":
        raise HTTPException(status_code=400, detail="No se cambia el plan del admin aqui")

    ahora = _ahora_utc()
    objetivo.rol = payload.plan
    fecha_fin = None
    if payload.plan == "pro" and payload.estado == "activa":
        fecha_fin = ahora + datetime.timedelta(days=30 * payload.meses)
    sesion.add(
        Suscripcion(
            usuario_id=objetivo.id,
            plan=payload.plan,
            estado=payload.estado,
            proveedor=payload.proveedor,
            proveedor_ref=payload.proveedor_ref,
            fecha_inicio=ahora,
            fecha_fin=fecha_fin,
        )
    )
    sesion.commit()
    sesion.refresh(objetivo)
    return {"usuario": _serializar_usuario(objetivo), "acceso": _acceso_plan(_plan_usuario(objetivo))}


@app.get("/api/v1/partidos/hoy", response_class=JSONResponse)
@app.get("/partidos/hoy", response_class=JSONResponse)
async def partidos_hoy(usuario=Depends(usuario_opcional)):
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        hoy = _hoy_lima().isoformat()
        plan = _plan_usuario(usuario)
        partidos = cargar_fixtures_restantes(desde=hoy, hasta=hoy)
        partidos_visibles = _recortar_partidos(partidos, plan)
        return {
            "fecha": hoy,
            "total": len(partidos_visibles),
            "total_disponible": len(partidos),
            "acceso": _acceso_plan(plan),
            "partidos": partidos_visibles,
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error al obtener partidos: {e}")


@app.get("/partidos/fecha/{fecha}", response_class=JSONResponse)
async def partidos_por_fecha(fecha: str, usuario=Depends(usuario_opcional)):
    try:
        fecha_dt = datetime.date.fromisoformat(fecha)
    except ValueError:
        raise HTTPException(status_code=400, detail="Formato de fecha invalido. Usar YYYY-MM-DD")

    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        plan = _plan_usuario(usuario)
        _validar_rango_futuro(fecha_dt, plan)
        partidos = cargar_fixtures_restantes(desde=fecha, hasta=fecha)
        partidos_visibles = _recortar_partidos(partidos, plan)
        return {
            "fecha": fecha,
            "total": len(partidos_visibles),
            "total_disponible": len(partidos),
            "acceso": _acceso_plan(plan),
            "partidos": partidos_visibles,
        }
    except Exception as e:
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"Error al obtener partidos: {e}")


@app.get("/api/v1/partidos/proximos", response_class=JSONResponse)
@app.get("/partidos/proximos", response_class=JSONResponse)
async def partidos_proximos(dias: int = 7, usuario=Depends(usuario_opcional)):
    plan = _plan_usuario(usuario)
    max_dias = int(_limites_plan(plan).get("dias_futuro", 7))
    if dias < 1:
        raise HTTPException(status_code=400, detail="dias debe ser mayor o igual a 1")
    if dias > max_dias:
        raise HTTPException(
            status_code=403,
            detail=f"Tu plan {plan} permite ver hasta {max_dias} dias hacia adelante",
        )
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        hoy = _hoy_lima()
        hasta = (hoy + datetime.timedelta(days=dias - 1)).isoformat()
        partidos = cargar_fixtures_restantes(desde=hoy.isoformat(), hasta=hasta)
        partidos_visibles = _recortar_partidos(partidos, plan)
        return {
            "generado_en": _ahora_utc().isoformat(),
            "dias": dias,
            "total": len(partidos_visibles),
            "total_disponible": len(partidos),
            "acceso": _acceso_plan(plan),
            "partidos": partidos_visibles,
        }
    except Exception as e:
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"Error obteniendo proximos partidos: {e}")


@app.get("/partidos/restantes", response_class=JSONResponse)
async def partidos_restantes(
    liga: str | None = None,
    desde: str | None = None,
    hasta: str | None = None,
    limite: int = 5000,
    usuario=Depends(usuario_opcional),
):
    plan = _plan_usuario(usuario)
    acceso = _acceso_plan(plan)
    for nombre, valor in {"desde": desde, "hasta": hasta}.items():
        if valor:
            try:
                datetime.date.fromisoformat(valor)
            except ValueError:
                raise HTTPException(
                    status_code=400,
                    detail=f"{nombre} invalido. Usar YYYY-MM-DD",
                )
    if limite < 1:
        raise HTTPException(status_code=400, detail="limite debe ser mayor o igual a 1")
    if limite > acceso["limite_partidos"]:
        raise HTTPException(
            status_code=403,
            detail=f"Tu plan {plan} permite hasta {acceso['limite_partidos']} partidos por consulta",
        )

    try:
        from motor.fixtures_restantes import (
            cargar_fixtures_restantes,
            metadata_fixtures_restantes,
        )

        hoy = _hoy_lima()
        desde_real = desde or hoy.isoformat()
        hasta_default = hoy + datetime.timedelta(days=acceso["dias_futuro"] - 1)
        hasta_real = hasta or hasta_default.isoformat()
        _validar_rango_futuro(datetime.date.fromisoformat(hasta_real), plan)
        partidos = cargar_fixtures_restantes(
            liga=liga,
            desde=desde_real,
            hasta=hasta_real,
            limite=limite,
        )
        partidos_visibles = _recortar_partidos(partidos, plan)
        return {
            "metadata": metadata_fixtures_restantes(),
            "filtros": {
                "liga": liga,
                "desde": desde_real,
                "hasta": hasta_real,
                "limite": limite,
            },
            "total": len(partidos_visibles),
            "total_disponible": len(partidos),
            "acceso": acceso,
            "partidos": partidos_visibles,
        }
    except Exception as e:
        if isinstance(e, HTTPException):
            raise
        raise HTTPException(status_code=500, detail=f"Error obteniendo partidos restantes: {e}")


@app.get("/api/v1/partidos/{partido_id}", response_class=JSONResponse)
@app.get("/prediccion/{partido_id}", response_class=JSONResponse)
async def obtener_prediccion(partido_id: str, usuario=Depends(usuario_opcional)):
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        plan = _plan_usuario(usuario)
        todos = cargar_fixtures_restantes()
        partido = next(
            (p for p in todos if str(p.get("fixture_id", "") or p.get("id", "")) == partido_id),
            None,
        )
        if partido is None:
            raise HTTPException(status_code=404, detail="Fixture no encontrado en el scraper")

        bandera, descripcion = _mapear_riesgo(str(partido.get("confianza", "media")))
        over25 = float(partido.get("over25") or 0.5)

        respuesta = {
            "partido_id": partido_id,
            "modelo": str(partido.get("origen_prob", "scraper")),
            "estado_modelo": "operativo" if partido.get("pl") is not None else "sin_modelo",
            "timestamp": _ahora_utc().isoformat(),
            "acceso": _acceso_plan(plan),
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
        if plan == "freemium":
            respuesta["mercados"]["1X2"].pop("cuota_1", None)
            respuesta["mercados"]["1X2"].pop("cuota_x", None)
            respuesta["mercados"]["1X2"].pop("cuota_2", None)
            respuesta["modelo_detalle"] = {
                "confianza": str(partido.get("confianza", "baja")),
                "lectura": "Resumen disponible en plan freemium. El detalle tecnico es Pro.",
            }
            respuesta["cuotas_reales"] = False
        return respuesta
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error en prediccion: {e}")


@app.get("/api/v1/en-vivo", response_class=JSONResponse)
@app.get("/api/v1/partidos/envivo", response_class=JSONResponse)
@app.get("/partidos/envivo", response_class=JSONResponse)
async def partidos_en_vivo(usuario=Depends(usuario_opcional)):
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        plan = _plan_usuario(usuario)
        todos = cargar_fixtures_restantes()
        partidos = [p for p in todos if str(p.get("estado", "")).lower() == "vivo"]
        partidos_visibles = _recortar_partidos(partidos, plan)
        return {
            "timestamp": _ahora_utc().isoformat(),
            "total": len(partidos_visibles),
            "total_disponible": len(partidos),
            "acceso": _acceso_plan(plan),
            "partidos": partidos_visibles,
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


@app.get("/api/v1/ligas", response_class=JSONResponse)
async def listar_ligas(usuario=Depends(usuario_opcional)):
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        cfg = _cargar_config().get("competiciones", {}).get("prioridad_producto", {})
        partidos = cargar_fixtures_restantes()
        ligas_fixtures = sorted({str(p.get("liga")) for p in partidos if p.get("liga")})
        return {
            "prioridad_producto": cfg,
            "ligas_activas": ligas_fixtures,
            "acceso": _acceso_plan(_plan_usuario(usuario)),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error listando ligas: {e}")


@app.get("/api/v1/ligas/{liga}/tabla", response_class=JSONResponse)
async def tabla_liga(liga: str, usuario=Depends(usuario_opcional)):
    try:
        from scrapers.tabla_espn import descargar_tabla

        tabla = descargar_tabla(liga)
        return {
            "liga": liga,
            "tabla": tabla or {},
            "acceso": _acceso_plan(_plan_usuario(usuario)),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo tabla: {e}")


@app.get("/api/v1/value-picks", response_class=JSONResponse)
async def value_picks(usuario=Depends(usuario_actual)):
    plan = _plan_usuario(usuario)
    if plan not in {"pro", "admin"}:
        raise HTTPException(status_code=403, detail="Value picks requiere plan PRO")
    try:
        from motor.fixtures_restantes import cargar_fixtures_restantes

        partidos = cargar_fixtures_restantes()
        picks = []
        for partido in partidos:
            evs = [
                float(partido.get("ev_local") or 0),
                float(partido.get("ev_empate") or 0),
                float(partido.get("ev_visitante") or 0),
            ]
            ev_max = max(evs)
            if ev_max >= 0.03:
                enriquecido = dict(partido)
                enriquecido["ev_max"] = round(ev_max, 4)
                picks.append(enriquecido)
        picks.sort(key=lambda item: item.get("ev_max", 0), reverse=True)
        return {"total": len(picks), "partidos": _recortar_partidos(picks, plan)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error obteniendo value picks: {e}")


@app.get("/api/v1/historico", response_class=JSONResponse)
async def historico_predicciones(usuario=Depends(usuario_actual)):
    plan = _plan_usuario(usuario)
    if plan not in {"pro", "admin"}:
        raise HTTPException(status_code=403, detail="Historico completo requiere plan PRO")
    resumen_path = Path(__file__).parent / "datos" / "procesados" / "backtest_resumen.json"
    tracking_path = Path(__file__).parent / "datos" / "tracking" / "resultados_historico.jsonl"
    resumen = {}
    if resumen_path.exists():
        resumen = json.loads(resumen_path.read_text(encoding="utf-8"))
    ultimos = []
    if tracking_path.exists():
        lineas = [line for line in tracking_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        ultimos = [json.loads(line) for line in lineas[-200:]]
    return {"resumen": resumen, "ultimos": ultimos}


@app.get("/api/v1/modelo/metricas", response_class=JSONResponse)
async def metricas_modelo(usuario=Depends(usuario_actual)):
    _requiere_admin(usuario)
    resumen_path = Path(__file__).parent / "datos" / "procesados" / "backtest_resumen.json"
    validacion_path = Path(__file__).parent / "datos" / "reportes" / "validacion_temporal.json"
    resumen = json.loads(resumen_path.read_text(encoding="utf-8")) if resumen_path.exists() else {}
    validacion = json.loads(validacion_path.read_text(encoding="utf-8")) if validacion_path.exists() else {}
    return {"backtest": resumen, "validacion_temporal": validacion}


@app.get("/api/v1/scrapers/estado", response_class=JSONResponse)
async def estado_scrapers(usuario=Depends(usuario_actual)):
    _requiere_admin(usuario)
    scrapers_cfg = _cargar_config().get("scrapers", {})
    return {
        "scrapers": [
            {"nombre": nombre, **(cfg if isinstance(cfg, dict) else {})}
            for nombre, cfg in scrapers_cfg.items()
        ],
        "timestamp": _ahora_utc().isoformat(),
    }


@app.post("/api/v1/modelo/reentrenar", response_class=JSONResponse)
async def reentrenar_modelo(usuario=Depends(usuario_actual)):
    _requiere_admin(usuario)
    import subprocess
    import sys

    script = Path(__file__).parent / "scripts" / "datos" / "descargar_y_entrenar.py"
    proceso = subprocess.Popen(
        [sys.executable, str(script), "--solo-actual"],
        cwd=str(Path(__file__).parent),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return {"estado": "iniciado", "pid": proceso.pid, "script": str(script)}


@app.post("/api/v1/subscriptions/create", response_class=JSONResponse)
async def crear_suscripcion(
    payload: SubscriptionCreateInput,
    usuario=Depends(usuario_actual),
):
    pagos = _pagos_config()
    if not bool(pagos.get("activo", False)):
        return {
            "estado": "pagos_desactivados_beta",
            "plan": payload.plan,
            "mensaje": "Los pagos estan desactivados durante la beta. Todos los usuarios registrados tienen acceso completo.",
        }
    precios = {
        "monthly": {"amount": 29.90, "title": "FutbolIA PRO mensual"},
        "yearly": {"amount": 249.90, "title": "FutbolIA PRO anual"},
    }
    plan = precios[payload.plan]
    access_token = os.getenv("MERCADOPAGO_ACCESS_TOKEN")
    if not access_token:
        return {
            "estado": "pendiente_configuracion",
            "plan": payload.plan,
            "amount": plan["amount"],
            "currency": "PEN",
            "mensaje": "Configura MERCADOPAGO_ACCESS_TOKEN para crear checkout real.",
        }
    try:
        import mercadopago

        sdk = mercadopago.SDK(access_token)
        preference = sdk.preference().create(
            {
                "items": [
                    {
                        "title": plan["title"],
                        "quantity": 1,
                        "unit_price": plan["amount"],
                        "currency_id": "PEN",
                    }
                ],
                "metadata": {"usuario_id": usuario.id, "plan": payload.plan},
            }
        )
        return preference["response"]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error Mercado Pago: {e}")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
