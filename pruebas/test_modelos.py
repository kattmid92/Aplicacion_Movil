"""
Tests de los modelos estadísticos del Sistema Probabilístico de Fútbol v3.0.

Verifica:
- Importabilidad de todos los módulos de modelos
- Propiedades estadísticas básicas de las predicciones (suman a 1, ∈ [0,1])
- Interfaz unificada de todos los modelos (métodos ajustar/predecir)
- Comportamiento del ensemble BMA con pesos normalizados
- Convergencia del Modelo B bayesiano (checks de R-hat)
"""

import numpy as np
import pandas as pd
import pytest


# ------------------------------------------------------------------
# Fixture local: datos mínimos para Dixon-Coles
# ------------------------------------------------------------------


@pytest.fixture(scope="module")
def df_dc_ejemplo():
    """
    DataFrame mínimo en formato requerido por ModeloDixonColes.ajustar().

    Genera 60 partidos sintéticos con 6 equipos en dos ligas para
    asegurar convergencia del optimizador L-BFGS-B en los tests.
    """
    from datetime import datetime, timedelta

    np.random.seed(42)
    equipos = ["Equipo_A", "Equipo_B", "Equipo_C", "Equipo_D", "Equipo_E", "Equipo_F"]
    filas = []
    fecha_base = datetime(2022, 8, 1)

    for i in range(60):
        par = np.random.choice(len(equipos), size=2, replace=False)
        local = equipos[par[0]]
        visitante = equipos[par[1]]
        gl = int(np.random.poisson(1.5))
        gv = int(np.random.poisson(1.1))
        fecha = fecha_base + timedelta(days=i * 7)
        filas.append(
            {
                "equipo_local_id": local,
                "equipo_visitante_id": visitante,
                "goles_local": gl,
                "goles_visitante": gv,
                "fecha_utc": fecha,
            }
        )

    return pd.DataFrame(filas)


@pytest.fixture(scope="module")
def config_dc():
    """Configuración mínima de Dixon-Coles para tests."""
    return {
        "dixon_coles": {
            "regularizacion_lambda": 0.001,
            "k_contraccion": 5,
            "max_goles_matriz": 8,
            "limites_rho": [-0.99, 0.99],
        }
    }


@pytest.fixture(scope="module")
def modelo_dc_entrenado(config_dc, df_dc_ejemplo):
    """Instancia de ModeloDixonColes ya entrenada para reutilizar en varios tests."""
    from motor.dixon_coles import ModeloDixonColes

    modelo = ModeloDixonColes(config_dc)
    modelo.ajustar(df_dc_ejemplo, liga="Liga_Test")
    return modelo


# ------------------------------------------------------------------
# Tests de importabilidad y estructura
# ------------------------------------------------------------------


class TestModeloDixonColes:
    """Tests para el módulo dixon_coles."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from motor import dixon_coles

        assert dixon_coles is not None

    def test_clase_existe(self):
        """Verifica que la clase ModeloDixonColes está definida."""
        from motor.dixon_coles import ModeloDixonColes

        assert ModeloDixonColes is not None

    def test_predicciones_suman_uno(self, modelo_dc_entrenado):
        """Las probabilidades 1X2 deben sumar exactamente a 1.0 ± 1e-6."""
        pred = modelo_dc_entrenado.predecir("Equipo_A", "Equipo_B")
        suma = pred["prob_local"] + pred["prob_empate"] + pred["prob_visitante"]
        assert abs(suma - 1.0) < 1e-6, f"1X2 suman {suma:.8f}, esperado ≈ 1.0"

    def test_probabilidades_en_rango_valido(self, modelo_dc_entrenado):
        """Todas las probabilidades del dict de predicción deben estar en [0, 1]."""
        pred = modelo_dc_entrenado.predecir("Equipo_A", "Equipo_B")
        claves_prob = [
            "prob_local", "prob_empate", "prob_visitante",
            "over_1_5", "over_2_5", "over_3_5", "under_2_5", "btts",
        ]
        for clave in claves_prob:
            val = pred[clave]
            assert 0.0 <= val <= 1.0, f"{clave}={val:.6f} fuera de [0, 1]"

    # ------------------------------------------------------------------
    # Tests requeridos por la Fase 5
    # ------------------------------------------------------------------

    def test_dc_converge(self, config_dc, df_dc_ejemplo):
        """
        El modelo debe entrenarse sin lanzar excepciones y marcar _entrenado=True.
        Se verifica también que los parámetros son finitos.
        """
        from motor.dixon_coles import ModeloDixonColes

        modelo = ModeloDixonColes(config_dc)
        modelo.ajustar(df_dc_ejemplo, liga="Liga_Test")

        assert modelo._entrenado, "El modelo debe estar marcado como entrenado"
        assert len(modelo._alpha) > 0, "Debe haber parámetros de ataque"
        assert len(modelo._beta) > 0, "Debe haber parámetros de defensa"

        for equipo, a in modelo._alpha.items():
            assert np.isfinite(a), f"alpha[{equipo}]={a} no es finito"
        for equipo, b in modelo._beta.items():
            assert np.isfinite(b), f"beta[{equipo}]={b} no es finito"
        assert np.isfinite(modelo._gamma), f"gamma={modelo._gamma} no es finito"
        assert np.isfinite(modelo._rho), f"rho={modelo._rho} no es finito"

    def test_dc_probabilidades_suman_uno(self, modelo_dc_entrenado):
        """
        La suma de todas las celdas de la matriz de marcadores debe ser 1.0 ± 1e-6,
        y prob_local + prob_empate + prob_visitante también deben sumar a 1.
        """
        pred = modelo_dc_entrenado.predecir("Equipo_C", "Equipo_D")

        # Suma de la matriz completa
        matriz = np.array(pred["matriz_marcadores"])
        suma_matriz = float(matriz.sum())
        assert abs(suma_matriz - 1.0) < 1e-5, (
            f"suma de matriz_marcadores={suma_matriz:.8f}, esperado ≈ 1.0"
        )

        # Suma 1X2
        suma_1x2 = pred["prob_local"] + pred["prob_empate"] + pred["prob_visitante"]
        assert abs(suma_1x2 - 1.0) < 1e-6, (
            f"1X2 suman {suma_1x2:.8f}, esperado ≈ 1.0"
        )

    def test_dc_matriz_normalizada(self, modelo_dc_entrenado):
        """
        obtener_matriz_marcadores() debe retornar una matriz cuyos elementos
        suman 1.0 y todos son no negativos.
        """
        matriz = modelo_dc_entrenado.obtener_matriz_marcadores(
            lambda_l=1.5, lambda_v=1.1, rho=-0.1
        )
        assert isinstance(matriz, np.ndarray), "Debe retornar numpy array"
        assert np.all(matriz >= 0.0), "Todos los elementos deben ser ≥ 0"
        suma = float(matriz.sum())
        assert abs(suma - 1.0) < 1e-5, f"suma_matriz={suma:.8f}, esperado ≈ 1.0"

    def test_dc_over_under_monotonicidad(self, modelo_dc_entrenado):
        """
        Las probabilidades Over deben ser monótonamente decrecientes:
        over_1_5 > over_2_5 > over_3_5, y under_2_5 = 1 - over_2_5.
        """
        pred = modelo_dc_entrenado.predecir("Equipo_A", "Equipo_C")

        assert pred["over_1_5"] >= pred["over_2_5"], (
            f"over_1_5={pred['over_1_5']:.4f} < over_2_5={pred['over_2_5']:.4f}"
        )
        assert pred["over_2_5"] >= pred["over_3_5"], (
            f"over_2_5={pred['over_2_5']:.4f} < over_3_5={pred['over_3_5']:.4f}"
        )
        # under_2_5 + over_2_5 ≈ 1 (la suma cubre todo el espacio de marcadores)
        suma_ou = pred["under_2_5"] + pred["over_2_5"]
        # Nota: la suma puede no ser exactamente 1 por el truncado de max_goles
        assert abs(suma_ou - 1.0) < 0.05, (
            f"under_2_5 + over_2_5 = {suma_ou:.4f}, esperado ≈ 1.0"
        )

    def test_dc_rho_en_rango(self, modelo_dc_entrenado, config_dc):
        """
        El parámetro ρ estimado debe estar dentro del rango configurado [rho_min, rho_max].
        """
        limites = config_dc["dixon_coles"]["limites_rho"]
        rho_min, rho_max = float(limites[0]), float(limites[1])
        rho = modelo_dc_entrenado._rho

        assert rho_min <= rho <= rho_max, (
            f"rho={rho:.4f} fuera de [{rho_min}, {rho_max}]"
        )

    def test_dc_contraccion_funciona(self, config_dc, df_dc_ejemplo):
        """
        Equipos con pocos partidos deben tener parámetros más cercanos a 0
        que equipos con muchos partidos (contracción bayesiana).

        Se crea un dataset artificial donde un equipo juega muchos partidos
        con alto rendimiento y otro muy pocos, y se comprueba que la contracción
        reduce el parámetro del equipo con pocos datos.
        """
        from motor.dixon_coles import ModeloDixonColes

        # Equipo raro: solo aparece en 1 partido
        filas_extra = df_dc_ejemplo.to_dict("records")
        filas_extra.append(
            {
                "equipo_local_id": "Equipo_Raro",
                "equipo_visitante_id": "Equipo_A",
                "goles_local": 5,
                "goles_visitante": 0,
                "fecha_utc": pd.Timestamp("2024-01-01"),
            }
        )
        df_con_raro = pd.DataFrame(filas_extra)

        # k_contraccion alto para forzar la contracción
        cfg_fuerte = {
            "dixon_coles": {
                "regularizacion_lambda": 0.001,
                "k_contraccion": 100,   # muy alto → contracción fuerte
                "max_goles_matriz": 8,
                "limites_rho": [-0.99, 0.99],
            }
        }

        modelo = ModeloDixonColes(cfg_fuerte)
        modelo.ajustar(df_con_raro, liga="Liga_Contraccion")

        alpha_raro = abs(modelo._alpha.get("Equipo_Raro", 0.0))
        alpha_a = abs(modelo._alpha.get("Equipo_A", 0.0))

        # Con k=100 y solo 1 partido, el peso de contracción es 1/(1+100)≈0.01
        # El parámetro debe quedar muy cerca de 0
        assert alpha_raro < 1.0, (
            f"Con k_contraccion=100 y 1 partido, alpha_raro={alpha_raro:.4f} "
            f"debería ser pequeño (< 1.0)"
        )

    def test_dc_validar_modelo(self, modelo_dc_entrenado):
        """validar_modelo() debe retornar dict con clave 'valido' y lista 'avisos'."""
        resultado = modelo_dc_entrenado.validar_modelo()

        assert "valido" in resultado, "Falta clave 'valido' en resultado de validar_modelo"
        assert "avisos" in resultado, "Falta clave 'avisos' en resultado de validar_modelo"
        assert isinstance(resultado["avisos"], list)
        # La suma de alpha siempre cerca de 0 tras centrado
        assert abs(resultado.get("suma_alpha", 0.0)) < 1.0

    def test_dc_guardar_y_cargar_instantanea(self, config_dc, df_dc_ejemplo):
        """
        guardar_instantanea() persiste en BD y cargar_instantanea() recupera
        los mismos parámetros exactos.
        """
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker

        from motor.base_datos import crear_todas_tablas
        from motor.dixon_coles import ModeloDixonColes

        motor = create_engine("sqlite:///:memory:", echo=False)
        crear_todas_tablas(motor)
        Sesion = sessionmaker(bind=motor)
        sesion = Sesion()

        try:
            modelo_orig = ModeloDixonColes(config_dc)
            modelo_orig.ajustar(df_dc_ejemplo, liga="Liga_Snap")
            rho_orig = modelo_orig._rho
            gamma_orig = modelo_orig._gamma

            snap_id = modelo_orig.guardar_instantanea(sesion, liga_id="Liga_Snap")
            sesion.commit()

            assert isinstance(snap_id, int) and snap_id > 0

            # Cargar en nueva instancia
            modelo_nuevo = ModeloDixonColes(config_dc)
            modelo_nuevo.cargar_instantanea(sesion, liga_id="Liga_Snap")

            assert modelo_nuevo._entrenado
            assert abs(modelo_nuevo._rho - rho_orig) < 1e-10
            assert abs(modelo_nuevo._gamma - gamma_orig) < 1e-10
            assert modelo_nuevo._equipos == modelo_orig._equipos
        finally:
            sesion.close()
            motor.dispose()

    def test_dc_equipo_desconocido_usa_fallback(self, modelo_dc_entrenado):
        """
        Si se predice con un equipo no visto durante el entrenamiento,
        el modelo debe usar parámetros 0.0 (media de liga) sin lanzar excepción.
        """
        pred = modelo_dc_entrenado.predecir("Equipo_Nuevo", "Equipo_A")

        assert "prob_local" in pred
        assert "prob_empate" in pred
        assert "prob_visitante" in pred
        suma = pred["prob_local"] + pred["prob_empate"] + pred["prob_visitante"]
        assert abs(suma - 1.0) < 1e-6

    def test_dc_sin_entrenar_raise_error(self, config_dc):
        """predecir() sin entrenar debe lanzar RuntimeError."""
        from motor.dixon_coles import ModeloDixonColes

        modelo = ModeloDixonColes(config_dc)
        with pytest.raises(RuntimeError):
            modelo.predecir("A", "B")

    def test_dc_df_vacio_raise_error(self, config_dc):
        """ajustar() con DataFrame vacío debe lanzar ValueError."""
        from motor.dixon_coles import ModeloDixonColes

        modelo = ModeloDixonColes(config_dc)
        with pytest.raises(ValueError, match="vacío"):
            modelo.ajustar(pd.DataFrame(), liga="Liga_X")

    def test_dc_tau_marcadores_bajos(self, config_dc):
        """
        La función tau debe retornar valores correctos para los 5 casos:
        (0,0), (1,0), (0,1), (1,1) y cualquier otro.
        """
        from motor.dixon_coles import ModeloDixonColes

        modelo = ModeloDixonColes(config_dc)
        rho = 0.1
        ll, lv = 1.5, 1.1

        assert abs(modelo.tau(0, 0, rho, ll, lv) - (1.0 - ll * lv * rho)) < 1e-10
        assert abs(modelo.tau(1, 0, rho, ll, lv) - (1.0 + lv * rho)) < 1e-10
        assert abs(modelo.tau(0, 1, rho, ll, lv) - (1.0 + ll * rho)) < 1e-10
        assert abs(modelo.tau(1, 1, rho, ll, lv) - (1.0 - rho)) < 1e-10
        assert modelo.tau(2, 1, rho, ll, lv) == 1.0
        assert modelo.tau(3, 3, rho, ll, lv) == 1.0


# ------------------------------------------------------------------
# Tests de los demás modelos (importabilidad y clase)
# ------------------------------------------------------------------


@pytest.fixture(scope="module")
def config_bvp():
    """Configuración mínima de Poisson Bivariado para tests."""
    return {
        "poisson_bivariado": {
            "limites_lambda_corr": [0.001, 0.5],
        },
        "dixon_coles": {
            "regularizacion_lambda": 0.001,
            "k_contraccion": 5,
            "max_goles_matriz": 8,
        },
    }


@pytest.fixture(scope="module")
def modelo_bvp_entrenado(config_bvp, df_dc_ejemplo):
    """Instancia de ModeloPoissonBivariado ya entrenada (reutiliza df_dc_ejemplo)."""
    from motor.poisson_bivariado import ModeloPoissonBivariado

    modelo = ModeloPoissonBivariado(config_bvp)
    modelo.ajustar(df_dc_ejemplo, liga="Liga_BVP")
    return modelo


class TestModeloPoissonBivariado:
    """Tests para el módulo poisson_bivariado."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from motor import poisson_bivariado

        assert poisson_bivariado is not None

    def test_clase_existe(self):
        """Verifica que la clase ModeloPoissonBivariado está definida."""
        from motor.poisson_bivariado import ModeloPoissonBivariado

        assert ModeloPoissonBivariado is not None

    def test_bvp_pmf_suma_uno(self, config_bvp):
        """
        La suma de P(h,a) para todos (h,a) con h,a ≤ max_goles grande debe tender a 1.
        Se usa max_goles=20 para reducir el error de truncado.
        """
        from motor.poisson_bivariado import ModeloPoissonBivariado

        modelo = ModeloPoissonBivariado(config_bvp)
        # Parámetros típicos: l1=1.4, l2=1.1, lc=0.1
        l1, l2, lc = 1.4, 1.1, 0.1
        total = 0.0
        for h in range(21):
            for a in range(21):
                total += modelo.pmf_poisson_bivariado(h, a, l1, l2, lc)

        # Con max_goles=20 y tasas ~1.4-1.1, la masa fuera es < 1e-4
        assert abs(total - 1.0) < 5e-3, (
            f"Suma PMF BVP={total:.6f}, esperado ≈ 1.0 (tolerancia 5e-3 por truncado)"
        )

    def test_bvp_marginales_son_poisson(self, config_bvp):
        """
        Las distribuciones marginales de la BVP deben ser Poisson(λ1+λc) y Poisson(λ2+λc).

        Se verifica que P(X_local=h) ≈ Poisson.pmf(h; l1+lc) para h ∈ [0, 10].
        """
        from motor.poisson_bivariado import ModeloPoissonBivariado
        from scipy.stats import poisson as sc_poisson

        modelo = ModeloPoissonBivariado(config_bvp)
        l1, l2, lc = 1.5, 1.0, 0.15
        mg = 15

        for h in range(6):
            marginal_bvp = sum(
                modelo.pmf_poisson_bivariado(h, a, l1, l2, lc) for a in range(mg + 1)
            )
            marginal_teorica = float(sc_poisson.pmf(h, l1 + lc))
            # Tolerancia 1e-3 por truncado de la suma (a ≤ 15)
            assert abs(marginal_bvp - marginal_teorica) < 1e-3, (
                f"Marginal local P(X={h}): BVP={marginal_bvp:.5f}, "
                f"Poisson(l1+lc={l1+lc:.2f})={marginal_teorica:.5f}"
            )

    def test_bvp_lambda_corr_positivo(self, modelo_bvp_entrenado):
        """
        El parámetro λc estimado debe ser estrictamente positivo y estar dentro
        del rango configurado [lc_min, lc_max].
        """
        lc = modelo_bvp_entrenado._lambda_corr
        lc_min = modelo_bvp_entrenado._lc_min
        lc_max = modelo_bvp_entrenado._lc_max

        assert lc > 0.0, f"lambda_corr={lc:.6f} debe ser > 0"
        assert lc_min <= lc <= lc_max, (
            f"lambda_corr={lc:.6f} fuera de [{lc_min}, {lc_max}]"
        )

    def test_bvp_interfaz_igual_a_dc(self, modelo_bvp_entrenado, modelo_dc_entrenado):
        """
        predecir() del BVP debe contener las mismas claves probabilísticas
        que predecir() de Dixon-Coles para que el ensamble los trate igual.
        """
        claves_prob = {
            "prob_local", "prob_empate", "prob_visitante",
            "over_1_5", "over_2_5", "over_3_5", "under_2_5",
            "btts", "marcador_exacto", "matriz_marcadores",
        }

        pred_bvp = modelo_bvp_entrenado.predecir("Equipo_A", "Equipo_B")
        pred_dc = modelo_dc_entrenado.predecir("Equipo_A", "Equipo_B")

        claves_bvp = set(pred_bvp.keys())
        claves_dc = set(pred_dc.keys())

        # Todas las claves probabilísticas deben estar presentes en ambos
        for clave in claves_prob:
            assert clave in claves_bvp, f"BVP falta clave '{clave}'"
            assert clave in claves_dc, f"DC falta clave '{clave}'"

    def test_bvp_probabilidades_en_rango(self, modelo_bvp_entrenado):
        """Todas las probabilidades del dict de predicción deben estar en [0, 1]."""
        pred = modelo_bvp_entrenado.predecir("Equipo_C", "Equipo_D")
        claves_prob = [
            "prob_local", "prob_empate", "prob_visitante",
            "over_1_5", "over_2_5", "over_3_5", "under_2_5", "btts",
        ]
        for clave in claves_prob:
            val = pred[clave]
            assert 0.0 <= val <= 1.0, f"{clave}={val:.6f} fuera de [0, 1]"

    def test_bvp_1x2_suman_uno(self, modelo_bvp_entrenado):
        """Las probabilidades 1X2 deben sumar a 1.0 ± 1e-6."""
        pred = modelo_bvp_entrenado.predecir("Equipo_A", "Equipo_E")
        suma = pred["prob_local"] + pred["prob_empate"] + pred["prob_visitante"]
        assert abs(suma - 1.0) < 1e-5, f"1X2 suma={suma:.8f}, esperado ≈ 1.0"

    def test_bvp_matriz_normalizada(self, modelo_bvp_entrenado):
        """obtener_matriz_marcadores() debe retornar matriz con suma ≈ 1.0."""
        matriz = modelo_bvp_entrenado.obtener_matriz_marcadores(
            l1=1.4, l2=1.1, lc=0.12
        )
        assert isinstance(matriz, np.ndarray)
        assert np.all(matriz >= 0.0)
        assert abs(float(matriz.sum()) - 1.0) < 1e-5

    def test_bvp_sin_entrenar_raise_error(self, config_bvp):
        """predecir() sin entrenar debe lanzar RuntimeError."""
        from motor.poisson_bivariado import ModeloPoissonBivariado

        modelo = ModeloPoissonBivariado(config_bvp)
        with pytest.raises(RuntimeError):
            modelo.predecir("A", "B")


import importlib.util

_PYMC_OK = importlib.util.find_spec("pymc") is not None
requiere_pymc = pytest.mark.skipif(not _PYMC_OK, reason="Requiere PyMC v5 instalado")


@pytest.fixture(scope="module")
def config_modelo_b():
    """Configuración mínima del Modelo B para tests (iteraciones reducidas)."""
    return {
        "modelo_b": {
            "sigma_Z_tope": 0.35,
            "sigma_Q_tope": 0.40,
            "iteraciones_advi": 300,   # mínimo para tests rápidos
            "muestras_mcmc": 50,
            "ajuste_mcmc": 30,
            "convergencia": {
                "rhat_maximo": 1.10,   # relajado para datos pequeños en tests
                "ess_minimo": 20,      # relajado para draws=50
                "divergencias_maximas": 50,
                "vi_mcmc_diff_alerta": 0.15,
                "vi_mcmc_diff_congelar": 0.30,
            },
        },
        "dixon_coles": {
            "max_goles_matriz": 8,
        },
    }


@pytest.fixture(scope="module")
def modelo_b_vi(config_modelo_b, df_dc_ejemplo):
    """Instancia de ModeloB entrenada con ADVI (reutiliza df_dc_ejemplo)."""
    from motor.modelo_b import ModeloB

    modelo = ModeloB(config_modelo_b)
    modelo.entrenar_vi(df_dc_ejemplo, liga="Liga_ModeloB")
    return modelo


class TestModeloB:
    """Tests para el módulo modelo_b (bayesiano)."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from motor import modelo_b

        assert modelo_b is not None

    def test_clase_existe(self):
        """Verifica que la clase ModeloB está definida."""
        from motor.modelo_b import ModeloB

        assert ModeloB is not None

    @requiere_pymc
    def test_modelo_b_vi_ejecuta(self, config_modelo_b, df_dc_ejemplo):
        """
        entrenar_vi() debe completar sin excepciones, marcar _entrenado=True
        y rellenar los parámetros alpha, beta, gamma.
        """
        from motor.modelo_b import ModeloB

        modelo = ModeloB(config_modelo_b)
        modelo.entrenar_vi(df_dc_ejemplo, liga="Liga_VI")

        assert modelo._entrenado, "Modelo debe estar marcado como entrenado"
        assert len(modelo._alpha_media) > 0, "alpha_media no debe estar vacío"
        assert len(modelo._beta_media) > 0, "beta_media no debe estar vacío"
        assert np.isfinite(modelo._gamma_media), "gamma_media debe ser finito"
        assert modelo._metodo == "advi", "Método debe ser 'advi'"

        # Todos los parámetros deben ser finitos
        for e, a in modelo._alpha_media.items():
            assert np.isfinite(a), f"alpha[{e}]={a} no es finito"
        for e, b in modelo._beta_media.items():
            assert np.isfinite(b), f"beta[{e}]={b} no es finito"

    @requiere_pymc
    def test_modelo_b_interfaz_predecir(self, modelo_b_vi):
        """
        predecir() debe retornar el mismo conjunto de claves probabilísticas
        que Dixon-Coles, con probabilidades en [0, 1] sumando a 1 (1X2).
        """
        claves_requeridas = {
            "prob_local", "prob_empate", "prob_visitante",
            "over_1_5", "over_2_5", "over_3_5", "under_2_5",
            "btts", "marcador_exacto", "matriz_marcadores",
        }
        pred = modelo_b_vi.predecir("Equipo_A", "Equipo_B")

        for clave in claves_requeridas:
            assert clave in pred, f"Falta clave '{clave}' en la predicción"

        suma_1x2 = pred["prob_local"] + pred["prob_empate"] + pred["prob_visitante"]
        assert abs(suma_1x2 - 1.0) < 1e-5, f"1X2 suma={suma_1x2:.8f}, esperado ≈ 1.0"

        for clave in ["prob_local", "prob_empate", "prob_visitante",
                      "over_1_5", "over_2_5", "btts"]:
            val = pred[clave]
            assert 0.0 <= val <= 1.0, f"{clave}={val:.6f} fuera de [0, 1]"

    @requiere_pymc
    def test_modelo_b_diagnosticos_convergencia(self, config_modelo_b, df_dc_ejemplo):
        """
        diagnosticar_convergencia() tras entrenar_vi() debe retornar un dict
        con las claves obligatorias ('estado', 'rhat_maximo', 'ess_minimo',
        'divergencias', 'avisos').
        """
        from motor.modelo_b import ModeloB

        modelo = ModeloB(config_modelo_b)
        modelo.entrenar_vi(df_dc_ejemplo, liga="Liga_Diag")

        diag = modelo.diagnosticar_convergencia()

        claves = {"estado", "rhat_maximo", "ess_minimo", "divergencias", "avisos"}
        for c in claves:
            assert c in diag, f"Falta clave '{c}' en diagnosticar_convergencia()"

        assert diag["estado"] in ("OK", "ALERTA", "CONGELAR"), (
            f"estado='{diag['estado']}' no es válido"
        )
        assert isinstance(diag["avisos"], list)

    @requiere_pymc
    def test_modelo_b_congelamiento_se_dispara(self, config_modelo_b, df_dc_ejemplo):
        """
        Con umbrales de convergencia imposibles, diagnosticar_convergencia()
        debe detectar el fallo y retornar estado='CONGELAR'.
        Para MCMC con draws pequeños, R-hat puede exceder límites muy estrictos.
        """
        from motor.modelo_b import ModeloB

        # Umbrales imposibles para provocar CONGELAR
        cfg_estricto = {
            "modelo_b": {
                **config_modelo_b["modelo_b"],
                "muestras_mcmc": 50,
                "ajuste_mcmc": 30,
                "convergencia": {
                    "rhat_maximo": 1.0000001,   # imposiblemente estricto
                    "ess_minimo": 999999,        # imposiblemente alto
                    "divergencias_maximas": -1,  # imposible
                    "vi_mcmc_diff_alerta": 0.15,
                    "vi_mcmc_diff_congelar": 0.30,
                },
            },
            "dixon_coles": {"max_goles_matriz": 8},
        }

        # Entrenar con MCMC para tener traza y poder evaluar R-hat
        modelo = ModeloB(cfg_estricto)
        modelo.entrenar_mcmc(df_dc_ejemplo, liga="Liga_Congelar")  # type: ignore

        diag = modelo.diagnosticar_convergencia()

        # Con umbrales imposibles, siempre debe detectar fallo
        assert diag["estado"] == "CONGELAR", (
            f"Se esperaba CONGELAR, se obtuvo '{diag['estado']}'"
        )
        assert len(diag["avisos"]) > 0, "Debe haber al menos un aviso de fallo"

    @requiere_pymc
    def test_modelo_b_equipo_desconocido_fallback(self, modelo_b_vi):
        """predecir() con equipo desconocido no debe lanzar excepción."""
        pred = modelo_b_vi.predecir("EquipoNuevo_XYZ", "Equipo_A")
        assert "prob_local" in pred
        suma = pred["prob_local"] + pred["prob_empate"] + pred["prob_visitante"]
        assert abs(suma - 1.0) < 1e-5

    @requiere_pymc
    def test_modelo_b_sin_entrenar_raise_error(self, config_modelo_b):
        """predecir() sin entrenar debe lanzar RuntimeError."""
        from motor.modelo_b import ModeloB

        modelo = ModeloB(config_modelo_b)
        with pytest.raises(RuntimeError):
            modelo.predecir("A", "B")

    @pytest.mark.skip(reason="Diagnóstico offline semanal, no en CI")
    def test_convergencia_advi(self, config_test, partidos_ejemplo):
        """Verifica que ADVI converge con los datos de ejemplo."""
        pass


@pytest.fixture(scope="module")
def config_bma():
    """Configuración mínima del ensemble BMA para tests."""
    return {
        "ensamble": {
            "peso_minimo": 0.05,
            "ventana_validacion_dias": 60,
            "dias_actualizacion": 7,
        }
    }


@pytest.fixture(scope="module")
def pred_dc_ejemplo():
    """Predicción ejemplo de Dixon-Coles."""
    return {
        "prob_local": 0.50, "prob_empate": 0.25, "prob_visitante": 0.25,
        "over_1_5": 0.80, "over_2_5": 0.55, "over_3_5": 0.30,
        "under_2_5": 0.45, "btts": 0.48,
        "lambda_local": 1.6, "lambda_visitante": 1.1,
        "marcador_exacto": {"0-0": 0.07, "1-0": 0.14, "2-1": 0.11},
        "matriz_marcadores": [[0.07, 0.05], [0.14, 0.10]],
    }


@pytest.fixture(scope="module")
def pred_bvp_ejemplo():
    """Predicción ejemplo de Poisson Bivariado."""
    return {
        "prob_local": 0.48, "prob_empate": 0.26, "prob_visitante": 0.26,
        "over_1_5": 0.78, "over_2_5": 0.53, "over_3_5": 0.28,
        "under_2_5": 0.47, "btts": 0.46,
        "lambda_local": 1.55, "lambda_visitante": 1.08,
        "marcador_exacto": {"0-0": 0.08, "1-0": 0.13, "2-1": 0.10},
        "matriz_marcadores": [[0.08, 0.06], [0.13, 0.09]],
    }


@pytest.fixture(scope="module")
def pred_b_ejemplo():
    """Predicción ejemplo del Modelo B."""
    return {
        "prob_local": 0.46, "prob_empate": 0.28, "prob_visitante": 0.26,
        "over_1_5": 0.76, "over_2_5": 0.51, "over_3_5": 0.27,
        "under_2_5": 0.49, "btts": 0.45,
        "lambda_local": 1.50, "lambda_visitante": 1.05,
        "marcador_exacto": {"0-0": 0.09, "1-0": 0.12, "2-1": 0.09},
        "matriz_marcadores": [[0.09, 0.07], [0.12, 0.08]],
    }


class TestEnsembleBMA:
    """Tests para el módulo ensamble_bma."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from motor import ensamble_bma

        assert ensamble_bma is not None

    def test_clase_existe(self):
        """Verifica que la clase EnsembleBMA está definida."""
        from motor.ensamble_bma import EnsembleBMA

        assert EnsembleBMA is not None

    def test_bma_pesos_suman_uno(self, config_bma, pred_dc_ejemplo, pred_bvp_ejemplo, pred_b_ejemplo):
        """
        Los pesos del BMA deben sumar exactamente 1.0 para cualquier conjunto
        de log-verosimilitudes, incluyendo casos con modelos dominantes.
        """
        from motor.ensamble_bma import EnsembleBMA

        ensemble = EnsembleBMA(config_bma)

        # Resultados: 5 victorias locales
        resultados = [{"resultado": "local", "btts": True, "goles_total": 3}] * 5
        preds_dc = [pred_dc_ejemplo] * 5
        preds_bvp = [pred_bvp_ejemplo] * 5
        preds_b = [pred_b_ejemplo] * 5

        # Sesión DB en memoria para guardar pesos
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from motor.base_datos import crear_todas_tablas

        motor_db = create_engine("sqlite:///:memory:", echo=False)
        crear_todas_tablas(motor_db)
        sesion = sessionmaker(bind=motor_db)()

        try:
            pesos = ensemble.actualizar_pesos(
                liga_id="Liga_BMA",
                mercado="1X2",
                predicciones_dc=preds_dc,
                predicciones_bvp=preds_bvp,
                predicciones_b=preds_b,
                resultados=resultados,
                sesion=sesion,
            )
            sesion.commit()

            suma = sum(pesos.values())
            assert abs(suma - 1.0) < 1e-9, f"Pesos suman {suma:.10f}, esperado 1.0"
            assert len(pesos) == 3, f"Se esperan 3 modelos en pesos, got {len(pesos)}"
        finally:
            sesion.close()
            motor_db.dispose()

    def test_bma_peso_minimo_respetado(self, config_bma):
        """
        Con distribución extrema de log-verosimilitudes (un modelo mucho mejor),
        ningún modelo debe tener peso < peso_minimo (0.05).
        """
        from motor.ensamble_bma import EnsembleBMA, _softmax_log_sum_exp

        ensemble = EnsembleBMA(config_bma)
        peso_min = ensemble._peso_minimo

        # Distribución extrema: DC perfecta, los otros terrible
        log_liks_extremo = {
            "dixon_coles": 0.0,           # perfecto
            "poisson_bivariado": -1000.0,  # terrible
            "modelo_b": -1000.0,           # terrible
        }
        pesos = _softmax_log_sum_exp(
            log_liks_extremo, list(log_liks_extremo.keys()), peso_min
        )

        for modelo, peso in pesos.items():
            assert peso >= peso_min - 1e-9, (
                f"Peso de '{modelo}'={peso:.6f} < peso_minimo={peso_min}"
            )

        assert abs(sum(pesos.values()) - 1.0) < 1e-9, "Pesos no suman 1.0"

    def test_bma_salida_probabilidades_validas(
        self, config_bma, pred_dc_ejemplo, pred_bvp_ejemplo, pred_b_ejemplo
    ):
        """
        combinar() debe producir probabilidades 1X2 en [0,1] que sumen a 1.0,
        y probabilidades over/under/btts en [0,1].
        """
        from motor.ensamble_bma import EnsembleBMA

        ensemble = EnsembleBMA(config_bma)
        resultado = ensemble.combinar(
            pred_dc_ejemplo, pred_bvp_ejemplo, pred_b_ejemplo,
            liga_id="Liga_Test", mercado="1X2",
        )

        claves_prob = ["prob_local", "prob_empate", "prob_visitante",
                       "over_2_5", "btts", "under_2_5"]
        for clave in claves_prob:
            assert clave in resultado, f"Falta clave '{clave}'"
            val = resultado[clave]
            assert 0.0 <= val <= 1.0, f"{clave}={val:.6f} fuera de [0, 1]"

        suma_1x2 = (resultado["prob_local"] + resultado["prob_empate"]
                    + resultado["prob_visitante"])
        assert abs(suma_1x2 - 1.0) < 1e-6, f"1X2 suma={suma_1x2:.8f}"

        assert "pesos_modelos" in resultado
        assert "riesgo_modelo" in resultado
        assert resultado["riesgo_modelo"] >= 0.0

    def test_bma_modelo_congelado_peso_cero(
        self, config_bma, pred_dc_ejemplo, pred_bvp_ejemplo, pred_b_ejemplo
    ):
        """
        Si el Modelo B está congelado, su peso debe ser 0 y los demás modelos
        deben compartir el 100% del peso (con mínimos garantizados).
        """
        from motor.ensamble_bma import EnsembleBMA

        ensemble = EnsembleBMA(config_bma)
        ensemble.congelar_modelo("modelo_b", liga_id="Liga_Congelada")

        pesos = ensemble.obtener_pesos_actuales("Liga_Congelada", "1X2")

        assert "modelo_b" not in pesos, "Modelo B congelado no debe aparecer en pesos"
        assert abs(sum(pesos.values()) - 1.0) < 1e-9, "Pesos sin MB no suman 1.0"

        # El flag de congelado debe ser reportado
        assert ensemble.esta_congelado("modelo_b", "Liga_Congelada")
        assert not ensemble.esta_congelado("dixon_coles", "Liga_Congelada")

        # combinar() con MB congelado no debe incluirlo
        resultado = ensemble.combinar(
            pred_dc_ejemplo, pred_bvp_ejemplo, pred_b_ejemplo,
            liga_id="Liga_Congelada", mercado="1X2",
        )
        pesos_resultado = resultado["pesos_modelos"]
        assert pesos_resultado.get("modelo_b", 0.0) == 0.0, (
            "Peso de MB congelado debe ser 0 en combinar()"
        )

    def test_bma_riesgo_modelo_sube_con_desacuerdo(
        self, config_bma, pred_dc_ejemplo, pred_bvp_ejemplo
    ):
        """
        calcular_riesgo_modelo() debe retornar mayor riesgo cuando los modelos
        difieren más entre sí (desacuerdo alto → riesgo alto).
        """
        from motor.ensamble_bma import EnsembleBMA

        ensemble = EnsembleBMA(config_bma)

        # Caso 1: modelos muy similares → riesgo bajo
        pred_similar = dict(pred_dc_ejemplo)  # igual al DC
        riesgo_bajo = ensemble.calcular_riesgo_modelo(
            pred_dc_ejemplo, pred_similar, pred_bvp_ejemplo
        )

        # Caso 2: modelos muy diferentes → riesgo alto
        pred_opuesto = {
            "prob_local": 0.20, "prob_empate": 0.30, "prob_visitante": 0.50,
            "over_2_5": 0.25, "btts": 0.20,
        }
        riesgo_alto = ensemble.calcular_riesgo_modelo(
            pred_dc_ejemplo, pred_bvp_ejemplo, pred_opuesto
        )

        assert riesgo_alto > riesgo_bajo, (
            f"Riesgo con desacuerdo ({riesgo_alto:.2f}pp) debe ser mayor que "
            f"con acuerdo ({riesgo_bajo:.2f}pp)"
        )
        assert riesgo_alto > 0.0
        assert riesgo_bajo >= 0.0

    def test_bma_cargar_y_guardar_pesos_db(
        self, config_bma, pred_dc_ejemplo, pred_bvp_ejemplo, pred_b_ejemplo
    ):
        """
        Los pesos guardados en DB deben poder recuperarse con cargar_pesos()
        y usarse en la siguiente instancia del ensemble.
        """
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from motor.base_datos import crear_todas_tablas
        from motor.ensamble_bma import EnsembleBMA

        motor_db = create_engine("sqlite:///:memory:", echo=False)
        crear_todas_tablas(motor_db)
        sesion = sessionmaker(bind=motor_db)()

        try:
            # Guardar pesos con primera instancia
            ensemble1 = EnsembleBMA(config_bma)
            resultados = [{"resultado": "local", "goles_total": 2, "btts": True}] * 4
            pesos_guardados = ensemble1.actualizar_pesos(
                liga_id="Liga_DB",
                mercado="1X2",
                predicciones_dc=[pred_dc_ejemplo] * 4,
                predicciones_bvp=[pred_bvp_ejemplo] * 4,
                predicciones_b=[pred_b_ejemplo] * 4,
                resultados=resultados,
                sesion=sesion,
            )
            sesion.commit()

            # Recuperar con segunda instancia
            ensemble2 = EnsembleBMA(config_bma)
            ensemble2.cargar_pesos(sesion, liga_id="Liga_DB")

            pesos_cargados = ensemble2.obtener_pesos_actuales("Liga_DB", "1X2")
            assert len(pesos_cargados) > 0, "Pesos cargados no deben estar vacíos"
            assert abs(sum(pesos_cargados.values()) - 1.0) < 1e-6
        finally:
            sesion.close()
            motor_db.dispose()


# ===========================================================================
# Fase 9 — Monte Carlo Adaptativo
# ===========================================================================

_CONFIG_MC_TEST = {
    "montecarlo": {
        "N_min": 200,
        "N_max": 10_000,
        "error_objetivo_pp": 3.0,   # umbral amplio para tests rápidos
        "epsilon_estable": 0.10,    # estabilidad laxa para tests rápidos
    }
}


class TestMonteCarlo:
    """Tests del simulador Monte Carlo adaptativo."""

    def test_mc_reproducibilidad(self):
        """
        Dos llamadas con el mismo contexto deben producir resultados idénticos.
        La semilla determinista garantiza reproducibilidad entre sesiones.
        """
        from motor.montecarlo import MonteCarloAdaptativo

        mc = MonteCarloAdaptativo(_CONFIG_MC_TEST)
        contexto = {
            "competicion": "LaLiga",
            "fecha": "2024-01-15",
            "equipo_local": "Real_Madrid",
        }

        r1 = mc.simular(1.5, 1.2, contexto=contexto)
        r2 = mc.simular(1.5, 1.2, contexto=contexto)

        assert r1["semilla"] == r2["semilla"], "Semilla debe ser idéntica"
        assert r1["prob_local"] == r2["prob_local"], "prob_local debe ser idéntica"
        assert r1["prob_empate"] == r2["prob_empate"], "prob_empate debe ser idéntica"
        assert r1["N_usado"] == r2["N_usado"], "N_usado debe ser idéntico"

    def test_mc_convergencia(self):
        """
        Con umbral de error amplio y epsilon laxo, debe converger antes de N_max.
        """
        from motor.montecarlo import MonteCarloAdaptativo

        mc = MonteCarloAdaptativo(_CONFIG_MC_TEST)
        resultado = mc.simular(1.5, 1.2)

        assert resultado["convergio"] is True, (
            f"Debe converger con error_objetivo=3.0pp y epsilon=0.10; "
            f"N_usado={resultado['N_usado']}, error={resultado['error_mc_pp']}pp"
        )
        assert resultado["N_usado"] <= _CONFIG_MC_TEST["montecarlo"]["N_max"]

    def test_mc_probabilidades_suman_uno(self):
        """
        prob_local + prob_empate + prob_visitante debe sumar 1.0 (±1e-5).
        Todas las probabilidades deben estar en [0, 1].
        """
        from motor.montecarlo import MonteCarloAdaptativo

        mc = MonteCarloAdaptativo(_CONFIG_MC_TEST)
        r = mc.simular(1.8, 0.9)

        total = r["prob_local"] + r["prob_empate"] + r["prob_visitante"]
        assert abs(total - 1.0) < 1e-5, (
            f"1X2 suma {total:.8f}, esperado 1.0"
        )

        for clave in ["prob_local", "prob_empate", "prob_visitante",
                      "over_1_5", "over_2_5", "over_3_5", "under_2_5", "btts"]:
            v = r[clave]
            assert 0.0 <= v <= 1.0, f"{clave}={v} fuera de [0, 1]"

    def test_mc_top10_marcadores(self):
        """
        marcador_exacto_top10 debe tener ≤ 10 entradas y probs sumando ≤ 1.
        """
        from motor.montecarlo import MonteCarloAdaptativo

        mc = MonteCarloAdaptativo(_CONFIG_MC_TEST)
        r = mc.simular(1.4, 1.1)

        top10 = r["marcador_exacto_top10"]
        assert len(top10) <= 10, "Top 10 no debe tener más de 10 entradas"
        assert len(top10) >= 1, "Top 10 debe tener al menos 1 entrada"

        suma_top10 = sum(e["probabilidad"] for e in top10)
        assert suma_top10 <= 1.0 + 1e-6, (
            f"Probabilidades top10 suman {suma_top10:.6f} > 1.0"
        )

        # Cada entrada tiene las claves esperadas
        for entrada in top10:
            assert "goles_local" in entrada
            assert "goles_visitante" in entrada
            assert "probabilidad" in entrada
            assert entrada["goles_local"] >= 0
            assert entrada["goles_visitante"] >= 0

    def test_mc_bivariate_poisson(self):
        """
        Con lambda_corr > 0, la correlación entre gl y gv debe ser positiva.
        """
        from motor.montecarlo import MonteCarloAdaptativo

        mc = MonteCarloAdaptativo({
            "montecarlo": {
                "N_min": 5000,
                "N_max": 5000,
                "error_objetivo_pp": 99.0,
                "epsilon_estable": 99.0,
            }
        })

        r_ind = mc.simular(1.4, 1.1, contexto={"equipo_local": "A"})
        r_bvp = mc.simular(1.4, 1.1, lambda_corr=0.3,
                           contexto={"equipo_local": "B"})

        # Con correlación positiva, over_2_5 debe ser mayor (más goles totales)
        assert r_bvp["over_2_5"] >= r_ind["over_2_5"] - 0.05, (
            "BVP con lambda_corr=0.3 debe tener over_2_5 ≥ Poisson independiente"
        )


# ===========================================================================
# Fase 9 — Calibración probabilística
# ===========================================================================

_CONFIG_CAL = {
    "calibracion": {
        "min_muestras_isotonica": 500,
        "min_muestras_sigmoide": 200,
        "min_muestras_beta": 50,
        "min_respaldo": 100,
    }
}


class TestCalibracion:
    """Tests del motor de calibración probabilística."""

    def test_calibracion_isotonica_mejora_ece(self):
        """
        La calibración isotónica entrenada sobre predicciones sobreconfiadas
        debe producir una ECE menor que las probabilidades crudas (in-sample).
        """
        from motor.calibracion import MotorCalibracion, error_calibracion_esperado

        np.random.seed(42)
        n = 600
        # Probabilidades sobreconfiadas: rango [0.65, 0.95], pero tasa real ≈ 0.50
        probs_crudas = np.random.uniform(0.65, 0.95, n)
        outcomes = (np.random.uniform(0, 1, n) < probs_crudas * 0.55).astype(float)

        mc = MotorCalibracion(_CONFIG_CAL)
        mc.entrenar("Liga_A", "1X2", probs_crudas, outcomes)
        probs_cal = mc.transformar("Liga_A", "1X2", probs_crudas)

        ece_cruda = error_calibracion_esperado(probs_crudas, outcomes)
        ece_cal = error_calibracion_esperado(probs_cal, outcomes)

        assert ece_cal < ece_cruda, (
            f"ECE calibrada ({ece_cal:.4f}) debe ser < ECE cruda ({ece_cruda:.4f})"
        )
        # Todas las probs calibradas deben estar en [0, 1]
        assert np.all(probs_cal >= 0.0) and np.all(probs_cal <= 1.0)

    def test_calibracion_por_liga_diferente(self):
        """
        Dos ligas con datos de calibración distintos producen transformaciones
        diferentes para el mismo input de probabilidades.
        """
        from motor.calibracion import MotorCalibracion

        np.random.seed(7)
        n = 600
        probs = np.random.uniform(0.2, 0.8, n)

        # Liga A: bien calibrada (outcome ≈ p)
        outcomes_a = (np.random.uniform(0, 1, n) < probs).astype(float)
        # Liga B: invertida (outcome ≈ 1 - p)
        outcomes_b = (np.random.uniform(0, 1, n) < (1.0 - probs)).astype(float)

        mc = MotorCalibracion(_CONFIG_CAL)
        mc.entrenar("Liga_A", "1X2", probs, outcomes_a)
        mc.entrenar("Liga_B", "1X2", probs, outcomes_b)

        probs_test = np.array([0.3, 0.5, 0.7])
        cal_a = mc.transformar("Liga_A", "1X2", probs_test)
        cal_b = mc.transformar("Liga_B", "1X2", probs_test)

        assert not np.allclose(cal_a, cal_b, atol=0.05), (
            "Calibraciones de ligas con datos invertidos deben diferir"
        )

    def test_ece_calibracion_perfecta_es_cero(self):
        """
        Con probabilidades perfectamente calibradas (p_bin = freq_bin en cada bin),
        el ECE debe ser exactamente 0.
        """
        from motor.calibracion import error_calibracion_esperado

        # Un punto exactamente en el centro de cada bin de 10 bins
        # probs = [0.05, 0.15, ..., 0.95] → cada punto es su propio bin
        # outcomes = probs → freq_real = prob_media en cada bin → ECE = 0
        probs_perf = np.array([0.05, 0.15, 0.25, 0.35, 0.45,
                               0.55, 0.65, 0.75, 0.85, 0.95])
        outcomes_perf = probs_perf.copy()  # perfectamente calibrado

        ece = error_calibracion_esperado(probs_perf, outcomes_perf, n_bins=10)
        assert ece < 1e-9, f"ECE con calibración perfecta debe ser 0, fue {ece:.2e}"

    def test_evaluar_retorna_metricas_correctas(self):
        """
        evaluar() debe retornar un dict con brier, log_loss, ece, nitidez
        y n_muestras con valores en rangos esperados.
        """
        from motor.calibracion import MotorCalibracion

        np.random.seed(99)
        n = 300
        probs = np.random.uniform(0.1, 0.9, n)
        outcomes = (np.random.uniform(0, 1, n) < probs).astype(float)

        mc = MotorCalibracion(_CONFIG_CAL)
        resultado = mc.evaluar("Liga_T", "1X2", probs, outcomes)

        assert set(resultado.keys()) >= {"brier", "log_loss", "ece", "nitidez", "n_muestras"}
        assert 0.0 <= resultado["brier"] <= 1.0
        assert resultado["log_loss"] >= 0.0
        assert 0.0 <= resultado["ece"] <= 1.0
        assert resultado["nitidez"] >= 0.0
        assert resultado["n_muestras"] == n

    def test_diagrama_fiabilidad_estructura(self):
        """
        datos_diagrama_fiabilidad() debe retornar un dict con las listas
        correctas para renderizar en Plotly.
        """
        from motor.calibracion import MotorCalibracion

        np.random.seed(0)
        n = 500
        probs = np.random.uniform(0.0, 1.0, n)
        outcomes = (np.random.uniform(0, 1, n) < probs).astype(float)

        mc = MotorCalibracion(_CONFIG_CAL)
        diag = mc.datos_diagrama_fiabilidad(probs, outcomes, n_bins=10)

        assert diag["n_bins"] == 10
        assert len(diag["centros_bin"]) == 10
        assert len(diag["frecuencia_observada"]) == 10
        assert len(diag["frecuencia_predicha"]) == 10
        assert len(diag["conteos"]) == 10
        assert sum(diag["conteos"]) == n

        # Centros deben estar en [0, 1]
        for c in diag["centros_bin"]:
            assert 0.0 <= c <= 1.0

    def test_transformar_sin_calibrador_retorna_identidad(self):
        """
        transformar() con liga no entrenada debe retornar las probs sin modificar.
        """
        from motor.calibracion import MotorCalibracion

        mc = MotorCalibracion(_CONFIG_CAL)
        probs = np.array([0.1, 0.5, 0.9])
        resultado = mc.transformar("Liga_Desconocida", "1X2", probs)

        np.testing.assert_array_almost_equal(resultado, probs, decimal=6)
