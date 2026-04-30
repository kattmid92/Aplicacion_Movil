from fastapi.testclient import TestClient

import main


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _db_url(path) -> str:
    return "sqlite:///" + str(path).replace("\\", "/")


def test_auth_planes_y_limites_por_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("FUTBOLIA_DATABASE_URL", _db_url(tmp_path / "producto.db"))
    monkeypatch.setenv("FUTBOLIA_SECRET_KEY", "test-secret")
    main._cargar_config.cache_clear()
    main._fabrica_sesion.cache_clear()

    with TestClient(main.app) as client:
        planes = client.get("/planes")
        assert planes.status_code == 200
        assert planes.json()["modelo_comercial"] == "beta abierta con acceso completo"
        assert planes.json()["pagos_activos"] is False
        assert planes.json()["planes"]["freemium"]["dias_futuro"] == 7
        assert planes.json()["planes"]["pro"]["dias_futuro"] == 30

        admin = client.post(
            "/auth/bootstrap-admin",
            json={
                "email": "admin@test.local",
                "password": "AdminPassword123",
                "nombre": "Admin",
            },
        )
        assert admin.status_code == 200
        admin_token = admin.json()["access_token"]

        repetido = client.post(
            "/auth/bootstrap-admin",
            json={"email": "otro@test.local", "password": "AdminPassword123"},
        )
        assert repetido.status_code == 409

        registro = client.post(
            "/auth/registro",
            json={
                "email": "user@test.local",
                "password": "UserPass123",
                "nombre": "Usuario Demo",
            },
        )
        assert registro.status_code == 200
        usuario = registro.json()["usuario"]
        assert usuario["rol"] == "freemium"
        assert usuario["plan_activo"] == "pro"

        login = client.post(
            "/auth/login",
            json={"email": "user@test.local", "password": "UserPass123"},
        )
        assert login.status_code == 200
        user_token = login.json()["access_token"]

        me = client.get("/me", headers=_auth(user_token))
        assert me.status_code == 200
        assert me.json()["usuario"]["plan_activo"] == "pro"

        abierto_beta = client.get("/partidos/proximos?dias=30")
        assert abierto_beta.status_code != 403

        upgrade = client.patch(
            f"/admin/usuarios/{usuario['id']}/plan",
            headers=_auth(admin_token),
            json={"plan": "pro", "meses": 1},
        )
        assert upgrade.status_code == 200
        assert upgrade.json()["usuario"]["plan_activo"] == "pro"

        me_pro = client.get("/me", headers=_auth(user_token))
        assert me_pro.status_code == 200
        assert me_pro.json()["usuario"]["plan_activo"] == "pro"

        bloqueado_pro = client.get("/partidos/proximos?dias=31", headers=_auth(user_token))
        assert bloqueado_pro.status_code == 403

    main._fabrica_sesion.cache_clear()
    main._cargar_config.cache_clear()
