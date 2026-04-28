"""
Tests del motor de riesgo del Sistema Probabilístico de Fútbol v3.0.

Verifica:
- Importabilidad del módulo de riesgo
- Asignación correcta de banderas según umbrales
- Cálculo de puntuación de riesgo con pesos configurados
- Casos límite: puntuación exactamente en el umbral
- Validación de que todas las banderas son válidas (VERDE/AMARILLO/ROJO)
"""

import numpy as np


# ------------------------------------------------------------------
# Config compartida
# ------------------------------------------------------------------

_CONFIG_RIESGO = {
    "motor_riesgo": {
        "pesos_riesgo_datos": {
            "RD_norm":               0.25,
            "contraccion":           0.25,
            "incertidumbre_arbitro": 0.20,
            "fatiga":                0.20,
            "altitud":               0.10,
        },
        "k_datos": 20.0,
        "umbrales_banderas": {
            "VERDE":    12.0,
            "AMARILLO": 20.0,
        },
    }
}


class TestMotorRiesgo:
    """Tests para el módulo riesgo."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from motor import riesgo
        assert riesgo is not None

    def test_clase_existe(self):
        """Verifica que la clase MotorRiesgo está definida."""
        from motor.riesgo import MotorRiesgo
        assert MotorRiesgo is not None

    def test_banderas_validas_definidas(self):
        """Verifica que las banderas VERDE/AMARILLO/ROJO están definidas en la clase."""
        from motor.riesgo import MotorRiesgo
        assert "VERDE" in MotorRiesgo.BANDERAS
        assert "AMARILLO" in MotorRiesgo.BANDERAS
        assert "ROJO" in MotorRiesgo.BANDERAS

    # ------------------------------------------------------------------
    # Test: riesgo_datos_rango_0_a_1
    # ------------------------------------------------------------------

    def test_riesgo_datos_rango_0_a_1(self):
        """
        calcular_riesgo_datos() debe retornar un valor en [0, 1] para
        cualquier combinación de componentes en [0, 1].
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)

        # Caso máximo: todos los componentes = 1 → riesgo = 1.0
        f_max = {
            "RD_norm": 1.0, "contraccion": 1.0,
            "incertidumbre_arbitro": 1.0, "fatiga": 1.0, "altitud": 1.0,
        }
        r_max = mr.calcular_riesgo_datos(f_max)
        assert abs(r_max - 1.0) < 1e-9, f"Máximo esperado 1.0, obtuvo {r_max}"

        # Caso mínimo: todos = 0 → riesgo = 0.0
        f_min = {k: 0.0 for k in f_max}
        r_min = mr.calcular_riesgo_datos(f_min)
        assert abs(r_min - 0.0) < 1e-9, f"Mínimo esperado 0.0, obtuvo {r_min}"

        # Rango para valores mixtos
        for _ in range(20):
            np.random.seed(42)
            f_rand = {
                k: float(np.random.uniform(0, 1))
                for k in ["RD_norm", "contraccion",
                          "incertidumbre_arbitro", "fatiga", "altitud"]
            }
            r = mr.calcular_riesgo_datos(f_rand)
            assert 0.0 <= r <= 1.0, f"Riesgo fuera de [0,1]: {r}"

    def test_pesos_suman_uno(self):
        """Los pesos de los componentes de riesgo deben sumar 1.0."""
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        suma = sum(mr._pesos.values())
        assert abs(suma - 1.0) < 1e-9, f"Pesos suman {suma:.6f}, esperado 1.0"

    # ------------------------------------------------------------------
    # Test: riesgo_modelo_cero_si_acuerdo
    # ------------------------------------------------------------------

    def test_riesgo_modelo_cero_si_acuerdo(self):
        """
        calcular_riesgo_modelo() debe retornar 0.0 cuando los tres modelos
        predicen exactamente la misma probabilidad.
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        riesgo = mr.calcular_riesgo_modelo(0.45, 0.45, 0.45)
        assert riesgo == 0.0, f"Con acuerdo total, riesgo debe ser 0, obtuvo {riesgo}"

    def test_riesgo_modelo_sube_con_desacuerdo(self):
        """
        Mayor desacuerdo entre modelos → mayor riesgo_modelo_pp.
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)

        riesgo_bajo = mr.calcular_riesgo_modelo(0.45, 0.46, 0.44)
        riesgo_alto = mr.calcular_riesgo_modelo(0.20, 0.50, 0.80)

        assert riesgo_alto > riesgo_bajo, (
            f"Desacuerdo alto ({riesgo_alto:.2f}pp) debe superar "
            f"desacuerdo bajo ({riesgo_bajo:.2f}pp)"
        )
        # std([0.2, 0.5, 0.8]) = std dev de 0.3 → 100 * 0.2449 ≈ 24.49pp
        assert riesgo_alto > 20.0

    # ------------------------------------------------------------------
    # Tests: banderas
    # ------------------------------------------------------------------

    def test_bandera_verde_error_bajo(self):
        """Error ≤ 12.0pp debe producir bandera VERDE."""
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        for error in [0.0, 5.0, 11.9, 12.0]:
            bandera = mr.asignar_bandera(error)
            assert bandera == "VERDE", (
                f"Error={error}pp debe ser VERDE, obtuvo {bandera}"
            )

    def test_bandera_amarillo_error_medio(self):
        """Error en (12.0, 20.0] pp debe producir bandera AMARILLO."""
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        for error in [12.001, 15.0, 19.9, 20.0]:
            bandera = mr.asignar_bandera(error)
            assert bandera == "AMARILLO", (
                f"Error={error}pp debe ser AMARILLO, obtuvo {bandera}"
            )

    def test_bandera_rojo_error_alto(self):
        """Error > 20.0pp debe producir bandera ROJO."""
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        for error in [20.001, 25.0, 50.0, 100.0]:
            bandera = mr.asignar_bandera(error)
            assert bandera == "ROJO", (
                f"Error={error}pp debe ser ROJO, obtuvo {bandera}"
            )

    # ------------------------------------------------------------------
    # Test: error_final
    # ------------------------------------------------------------------

    def test_calcular_error_final_cero_si_todo_cero(self):
        """Error final = 0 cuando todos los componentes son 0."""
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        ef = mr.calcular_error_final(
            error_mc_pp=0.0,
            riesgo_modelo_pp=0.0,
            riesgo_datos=0.0,
        )
        assert ef == 0.0

    def test_calcular_error_final_formula_euclidiana(self):
        """
        Error final debe ser √(error_mc² + riesgo_modelo² + (k*datos)²).
        Verificar con valores conocidos.
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        # k_datos=20, riesgo_datos=0.5 → componente_datos=10pp
        # error_mc=3pp, riesgo_modelo=4pp → esperado = √(9+16+100) = √125 ≈ 11.18pp
        ef = mr.calcular_error_final(
            error_mc_pp=3.0,
            riesgo_modelo_pp=4.0,
            riesgo_datos=0.5,
        )
        esperado = np.sqrt(3.0**2 + 4.0**2 + (20.0 * 0.5)**2)
        assert abs(ef - esperado) < 1e-6, f"Error final: {ef:.6f} ≠ {esperado:.6f}"

    # ------------------------------------------------------------------
    # Test: evaluar_partido
    # ------------------------------------------------------------------

    def test_evaluar_partido_retorna_estructura_completa(self):
        """
        evaluar_partido() debe retornar un dict con todas las claves esperadas.
        """
        from motor.riesgo import MotorRiesgo

        mr = MotorRiesgo(_CONFIG_RIESGO)
        features = {
            "RD_norm": 0.3, "contraccion": 0.2,
            "incertidumbre_arbitro": 0.4, "fatiga": 0.1, "altitud": 0.05,
        }
        preds = {
            "dc":  {"prob_local": 0.45},
            "bvp": {"prob_local": 0.44},
            "b":   {"prob_local": 0.46},
        }
        mc = {"error_mc_pp": 2.5}

        resultado = mr.evaluar_partido(features, preds, mc)

        for clave in ["riesgo_datos", "riesgo_modelo_pp", "error_mc_pp",
                      "error_final_pp", "bandera", "detalle_riesgo_datos"]:
            assert clave in resultado, f"Clave '{clave}' faltante en resultado"

        assert resultado["bandera"] in ("VERDE", "AMARILLO", "ROJO")
        assert 0.0 <= resultado["riesgo_datos"] <= 1.0
        assert resultado["riesgo_modelo_pp"] >= 0.0
        assert resultado["error_final_pp"] >= 0.0
