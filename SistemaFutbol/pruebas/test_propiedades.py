"""
Tests de propiedades (property-based testing) del Sistema Probabilístico de Fútbol v3.0.

Usa Hypothesis para verificar invariantes matemáticas del sistema:
- Las probabilidades siempre son ∈ [0, 1]
- Las probabilidades de mercados mutuamente excluyentes suman ≤ 1
- Las cuotas son siempre > 1.0 para cualquier probabilidad válida
- El margen efectivo es siempre positivo
- El factor de corrección τ de Dixon-Coles es siempre positivo
- La matriz de marcadores exactos siempre suma ≤ 1.0
- Over/Under: monotonicidad respecto al umbral
- Error final siempre positivo, bandera siempre asignada
"""

import numpy as np
from hypothesis import HealthCheck, given, settings, assume
from hypothesis import strategies as st


# ─────────────────────────────────────────────────────────────────────────────
# Configuraciones mínimas para las clases del motor
# ─────────────────────────────────────────────────────────────────────────────

_CFG_DC = {}  # ModeloDixonColes acepta dict vacío (usa valores por defecto)

_CFG_CUOTAS = {
    "cuotas": {
        "margen_base": 0.045,
        "margen_maximo": 0.120,
        "k_bandera": {"VERDE": 0.0, "AMARILLO": 0.025, "ROJO": 0.05},
        "cuota_minima": 1.01,
        "cuota_maxima": 100.0,
    }
}

_CFG_RIESGO = {
    "motor_riesgo": {
        "pesos_riesgo_datos": {
            "RD_norm": 0.25,
            "contraccion": 0.25,
            "incertidumbre_arbitro": 0.20,
            "fatiga": 0.20,
            "altitud": 0.10,
        },
        "k_datos": 20.0,
        "umbrales_banderas": {"VERDE": 12.0, "AMARILLO": 20.0},
    }
}


# ─────────────────────────────────────────────────────────────────────────────
# Estrategias reutilizables
# ─────────────────────────────────────────────────────────────────────────────

_prob_valida    = st.floats(min_value=0.01, max_value=0.99,  allow_nan=False, allow_infinity=False)
_lambda_valida  = st.floats(min_value=0.10, max_value=5.0,   allow_nan=False, allow_infinity=False)
_lambda_pequena = st.floats(min_value=0.10, max_value=2.5,   allow_nan=False, allow_infinity=False)
_margen_valido  = st.floats(min_value=0.01, max_value=0.20,  allow_nan=False, allow_infinity=False)
_rho_pequeno    = st.floats(min_value=-0.15, max_value=0.15, allow_nan=False, allow_infinity=False)
_rho_valido     = st.floats(min_value=-0.99, max_value=0.99, allow_nan=False, allow_infinity=False)
_goles          = st.integers(min_value=0, max_value=8)


# ─────────────────────────────────────────────────────────────────────────────
# Tests de propiedades de la configuración
# ─────────────────────────────────────────────────────────────────────────────

class TestPropiedadesConfig:
    """Tests de propiedades de la configuración del sistema."""

    def test_pesos_riesgo_suman_uno(self, config_test):
        """
        Invariante: los pesos del motor de riesgo deben sumar exactamente 1.0.
        """
        pesos = config_test["motor_riesgo"]["pesos_riesgo_datos"]
        suma = sum(pesos.values())
        assert abs(suma - 1.0) < 1e-9, f"Pesos de riesgo suman {suma}, no 1.0"

    def test_peso_minimo_en_rango_valido(self, config_test):
        """
        Invariante: el peso mínimo del BMA debe estar en (0, 1/3)
        para que los 3 modelos siempre puedan tener pesos válidos.
        """
        peso_min = config_test["ensamble"]["peso_minimo"]
        assert 0 < peso_min < 1.0 / 3.0

    def test_umbrales_riesgo_ordenados(self, config_test):
        """
        Invariante: umbral VERDE < umbral AMARILLO (el rojo es por defecto).
        """
        umbrales = config_test["motor_riesgo"]["umbrales_banderas"]
        assert umbrales["VERDE"] < umbrales["AMARILLO"]

    def test_margen_base_menor_que_maximo(self, config_test):
        """
        Invariante: margen_base < margen_maximo.
        """
        cuotas = config_test["cuotas"]
        assert cuotas["margen_base"] < cuotas["margen_maximo"]

    def test_n_min_menor_que_n_max(self, config_test):
        """
        Invariante: N_min < N_max en configuración de Monte Carlo.
        """
        mc = config_test["montecarlo"]
        assert mc["N_min"] < mc["N_max"]

    def test_limites_rho_dixon_coles(self, config_test):
        """
        Invariante: límites de ρ deben ser (-1, 1) o un subconjunto estricto.
        """
        limites = config_test["dixon_coles"]["limites_rho"]
        assert len(limites) == 2
        assert -1.0 <= limites[0] < 0
        assert 0 < limites[1] <= 1.0

    def test_factor_roja_decreciente(self, config_test):
        """
        Invariante: el factor de penalización por expulsiones debe ser decreciente.
        Más expulsiones → factor menor.
        """
        factores = config_test["en_vivo"]["factor_roja"]
        valores = [factores[k] for k in sorted(factores.keys())]
        for i in range(len(valores) - 1):
            assert valores[i] >= valores[i + 1], (
                f"factor_roja no es decreciente: {valores}"
            )


# ─────────────────────────────────────────────────────────────────────────────
# Tests de propiedades matemáticas con Hypothesis
# ─────────────────────────────────────────────────────────────────────────────

class TestPropiedadesMatematicas:
    """Tests de propiedades matemáticas con Hypothesis (property-based testing)."""

    # ── Dixon-Coles: τ positivo para entradas válidas ────────────────────────

    @given(
        goles_local=_goles,
        goles_visitante=_goles,
        rho=_rho_pequeno,
        lambda_l=_lambda_pequena,
        lambda_v=_lambda_pequena,
    )
    @settings(max_examples=500, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
    def test_tau_dixon_coles_positivo(
        self, goles_local, goles_visitante, rho, lambda_l, lambda_v
    ):
        """
        Invariante: τ(g_l, g_v, ρ, λ_l, λ_v) > 0 para entradas dentro del rango
        operacional del modelo Dixon-Coles.

        Las restricciones que garantizan τ > 0 son:
            (0,0): 1 - λ_l · λ_v · ρ > 0  ⟺  ρ < 1/(λ_l·λ_v)
            (1,0): 1 + λ_v · ρ > 0         ⟺  ρ > -1/λ_v
            (0,1): 1 + λ_l · ρ > 0         ⟺  ρ > -1/λ_l
            (1,1): 1 - ρ > 0               ⟺  ρ < 1 (siempre con |ρ| ≤ 0.15)
        """
        from motor.dixon_coles import ModeloDixonColes

        # Descartar entradas que violarían las restricciones de τ > 0
        assume(1.0 - lambda_l * lambda_v * rho > 0.0)
        assume(1.0 + lambda_v * rho > 0.0)
        assume(1.0 + lambda_l * rho > 0.0)

        dc = ModeloDixonColes(_CFG_DC)
        tau_val = dc.tau(goles_local, goles_visitante, rho, lambda_l, lambda_v)

        assert tau_val > 0.0, (
            f"τ({goles_local},{goles_visitante},ρ={rho:.3f},"
            f"λl={lambda_l:.2f},λv={lambda_v:.2f}) = {tau_val:.6f} ≤ 0"
        )

    # ── Dixon-Coles: matriz de marcadores suma ≈ 1 ───────────────────────────

    @given(lambda_l=_lambda_pequena, lambda_v=_lambda_pequena, rho=_rho_pequeno)
    @settings(max_examples=500, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
    def test_dc_matriz_suma_uno(self, lambda_l, lambda_v, rho):
        """
        Invariante: sum(matriz_marcadores) ≈ 1.0 para cualquier λ y ρ válidos.

        La matriz se renormaliza internamente, así que debe sumar exactamente
        (o muy cerca de) 1.0 incluso con truncado en max_goles=10.
        """
        from motor.dixon_coles import ModeloDixonColes

        # Asegurar que todas las correcciones τ serán positivas
        assume(1.0 - lambda_l * lambda_v * rho > 0.0)
        assume(1.0 + lambda_v * rho > 0.0)
        assume(1.0 + lambda_l * rho > 0.0)

        dc = ModeloDixonColes(_CFG_DC)
        matriz = dc.obtener_matriz_marcadores(lambda_l, lambda_v, rho=rho, max_goles=10)
        suma = float(np.sum(matriz))

        assert abs(suma - 1.0) < 0.02, (
            f"Suma de la matriz = {suma:.6f} (esperado ≈ 1.0) "
            f"para λl={lambda_l:.2f}, λv={lambda_v:.2f}, ρ={rho:.3f}"
        )

    # ── Over/Under: monotonicidad respecto al umbral ──────────────────────────

    @given(
        lambda_l=st.floats(min_value=0.30, max_value=3.5, allow_nan=False, allow_infinity=False),
        lambda_v=st.floats(min_value=0.30, max_value=3.5, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=500, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
    def test_over_under_monotonicidad(self, lambda_l, lambda_v):
        """
        Invariante: P(Over 3.5) ≤ P(Over 2.5) ≤ P(Over 1.5) para cualquier λ.

        Si se aumenta el umbral de goles, la probabilidad de superarlo decrece.
        Usa la matriz Dixon-Coles con ρ=0 (sin corrección) para aislar
        la propiedad de Over/Under de la corrección de marcadores bajos.
        """
        from motor.dixon_coles import ModeloDixonColes

        dc = ModeloDixonColes(_CFG_DC)
        # rho=0.0 → todas las τ = 1, cálculo Poisson independiente puro
        matriz = dc.obtener_matriz_marcadores(lambda_l, lambda_v, rho=0.0, max_goles=10)

        def _prob_over(mat: np.ndarray, umbral_int: int) -> float:
            """P(total_goles > umbral_int) desde la matriz de marcadores."""
            filas, cols = mat.shape
            p_bajo = 0.0
            for i in range(filas):
                for j in range(cols):
                    if i + j <= umbral_int:
                        p_bajo += mat[i, j]
            return float(1.0 - p_bajo)

        p_over15 = _prob_over(matriz, 1)
        p_over25 = _prob_over(matriz, 2)
        p_over35 = _prob_over(matriz, 3)

        tolerancia = 1e-9
        assert p_over35 <= p_over25 + tolerancia, (
            f"Monotonicidad rota: P(>3.5)={p_over35:.4f} > P(>2.5)={p_over25:.4f} "
            f"para λl={lambda_l:.2f}, λv={lambda_v:.2f}"
        )
        assert p_over25 <= p_over15 + tolerancia, (
            f"Monotonicidad rota: P(>2.5)={p_over25:.4f} > P(>1.5)={p_over15:.4f} "
            f"para λl={lambda_l:.2f}, λv={lambda_v:.2f}"
        )
        # Todas deben estar en [0, 1]
        for p in (p_over15, p_over25, p_over35):
            assert -tolerancia <= p <= 1.0 + tolerancia

    # ── Motor de cuotas: Σ(1/cuota) > 1 (sin arbitraje) ─────────────────────

    @given(
        p_local=_prob_valida,
        p_empate=_prob_valida,
        margen=_margen_valido,
    )
    @settings(max_examples=500, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
    def test_cuotas_margen_positivo(self, p_local, p_empate, margen):
        """
        Invariante: Σ(1/cuota_i) > 1.0 para cualquier probabilidad y margen válidos.

        El sobrequotient siempre debe ser mayor que 1 (no existe arbitraje).
        """
        from motor.cuotas import MotorCuotas

        p_visitante = max(0.01, 1.0 - p_local - p_empate)
        total = p_local + p_empate + p_visitante
        p_local /= total
        p_empate /= total
        p_visitante /= total

        assume(min(p_local, p_empate, p_visitante) > 0.005)

        cfg = {
            "cuotas": {
                "margen_base": margen,
                "margen_maximo": max(margen + 0.01, 0.25),
                "k_bandera": {"VERDE": 0.0, "AMARILLO": 0.025, "ROJO": 0.05},
                "cuota_minima": 1.01,
                "cuota_maxima": 100.0,
            }
        }
        mc = MotorCuotas(cfg)
        resultado = mc.calcular_cuotas([p_local, p_empate, p_visitante], bandera="VERDE")

        cuotas = resultado["cuotas"]  # lista de 3 floats
        sobrequotient = sum(1.0 / c for c in cuotas)

        assert sobrequotient > 1.0, (
            f"Sobrequotient = {sobrequotient:.4f} ≤ 1.0 — existe arbitraje implícito. "
            f"Cuotas: {cuotas}"
        )
        for c in cuotas:
            assert c >= 1.00, f"Cuota {c:.4f} < 1.0 (valor inválido)"

    # ── Motor de riesgo: error_final siempre ≥ 0 ─────────────────────────────

    @given(
        riesgo_datos=st.floats(min_value=0.0, max_value=1.0,  allow_nan=False, allow_infinity=False),
        riesgo_modelo=st.floats(min_value=0.0, max_value=30.0, allow_nan=False, allow_infinity=False),
        error_mc=st.floats(min_value=0.0, max_value=15.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=500, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
    def test_error_final_positivo(self, riesgo_datos, riesgo_modelo, error_mc):
        """
        Invariante: error_final ≥ 0 para cualquier combinación válida de componentes.

        El error final es la norma euclídea de los tres componentes de riesgo;
        por construcción matemática, es siempre ≥ 0.
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CFG_RIESGO)
        # Firma: calcular_error_final(error_mc_pp, riesgo_modelo_pp, riesgo_datos)
        error_final = mr.calcular_error_final(error_mc, riesgo_modelo, riesgo_datos)

        assert error_final >= 0.0, (
            f"error_final = {error_final:.4f} < 0 "
            f"(datos={riesgo_datos:.3f}, modelo={riesgo_modelo:.3f}, mc={error_mc:.3f})"
        )

    # ── Motor de riesgo: bandera siempre en {VERDE, AMARILLO, ROJO} ──────────

    @given(
        error_final=st.floats(min_value=0.0, max_value=50.0, allow_nan=False, allow_infinity=False),
    )
    @settings(max_examples=500, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
    def test_bandera_siempre_asignada(self, error_final):
        """
        Invariante: la bandera de riesgo es siempre VERDE, AMARILLO o ROJO.

        No puede existir ningún error_final para el que la bandera sea indefinida
        o None. Cubre todo el rango de 0.0 a 50.0 pp.
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CFG_RIESGO)
        bandera = mr.asignar_bandera(error_final)

        assert bandera in {"VERDE", "AMARILLO", "ROJO"}, (
            f"Bandera inválida '{bandera}' para error_final={error_final:.2f} pp"
        )
