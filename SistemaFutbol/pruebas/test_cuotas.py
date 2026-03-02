"""
Tests del motor de cuotas del Sistema Probabilístico de Fútbol v3.0.

Verifica:
- Importabilidad del módulo de cuotas
- Conversión correcta probabilidad → cuota (Power Method)
- Margen efectivo correcto por bandera de riesgo
- Monotonicidad: mayor prob → menor cuota
- Anti-arbitraje: Σ(1/cuota) > 1.0
- Margen real ≈ margen configurado
- Overround consistente en mercado 1X2
"""

import numpy as np


# ------------------------------------------------------------------
# Config compartida
# ------------------------------------------------------------------

_CONFIG_CUOTAS = {
    "cuotas": {
        "margen_base":   0.045,
        "margen_maximo": 0.120,
        "k_bandera": {
            "VERDE":    0.000,
            "AMARILLO": 0.025,
            "ROJO":     0.050,
        },
    }
}


class TestMotorCuotas:
    """Tests para el módulo cuotas."""

    def test_importar_modulo(self):
        """Verifica que el módulo es importable sin errores."""
        from motor import cuotas
        assert cuotas is not None

    def test_clase_existe(self):
        """Verifica que la clase MotorCuotas está definida."""
        from motor.cuotas import MotorCuotas
        assert MotorCuotas is not None

    # ------------------------------------------------------------------
    # Margen efectivo
    # ------------------------------------------------------------------

    def test_margen_verde_es_base(self):
        """Margen VERDE = margen_base + 0 = 4.5%."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        assert abs(mc.margen_efectivo("VERDE") - 0.045) < 1e-9

    def test_margen_amarillo_correcto(self):
        """Margen AMARILLO = 4.5% + 2.5% = 7.0%."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        assert abs(mc.margen_efectivo("AMARILLO") - 0.070) < 1e-9

    def test_margen_rojo_correcto(self):
        """Margen ROJO = 4.5% + 5.0% = 9.5%."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        assert abs(mc.margen_efectivo("ROJO") - 0.095) < 1e-9

    # ------------------------------------------------------------------
    # Test: cuotas_monotonicidad
    # ------------------------------------------------------------------

    def test_cuotas_monotonicidad(self):
        """
        Mayor probabilidad → menor cuota.
        p_local > p_empate > p_visitante  →  cuota_local < cuota_empate < cuota_visitante
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = [0.55, 0.25, 0.20]   # local > empate > visitante

        res = mc.calcular_cuotas(probs, "VERDE", "1X2")
        cuotas = res["cuotas"]

        assert cuotas[0] < cuotas[1] < cuotas[2], (
            f"Monotonicidad violada: cuotas={cuotas} para probs={probs}"
        )

    def test_cuotas_monotonicidad_dict(self):
        """
        Monotonicidad con input tipo dict (local/empate/visitante).
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = {"local": 0.60, "empate": 0.25, "visitante": 0.15}

        res = mc.calcular_cuotas(probs, "AMARILLO", "1X2")
        cuotas = res["cuotas"]

        assert cuotas["local"] < cuotas["empate"] < cuotas["visitante"], (
            f"Monotonicidad violada: {cuotas}"
        )

    # ------------------------------------------------------------------
    # Test: cuotas_sin_arbitraje
    # ------------------------------------------------------------------

    def test_cuotas_sin_arbitraje(self):
        """
        Σ(1/cuota_i) debe ser estrictamente mayor que 1.0 (sin arbitraje).
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)

        for bandera in ["VERDE", "AMARILLO", "ROJO"]:
            probs = [0.45, 0.30, 0.25]
            res = mc.calcular_cuotas(probs, bandera)
            cuotas = res["cuotas"]
            suma_inv = sum(1.0 / c for c in cuotas)
            assert suma_inv > 1.0, (
                f"Arbitraje detectado en bandera={bandera}: Σ(1/cuota)={suma_inv:.6f}"
            )

    # ------------------------------------------------------------------
    # Test: cuotas_margen_correcto
    # ------------------------------------------------------------------

    def test_cuotas_margen_correcto(self):
        """
        El overround real (Σ 1/cuota - 1) debe coincidir con el margen_total
        con precisión < 1e-4 (tolerancia por el clip de cuota mínima).
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = [0.45, 0.30, 0.25]  # suma = 1.0

        for bandera in ["VERDE", "AMARILLO", "ROJO"]:
            res = mc.calcular_cuotas(probs, bandera)
            overround = res["overround"]
            margen = res["margen_total"]

            assert abs(overround - margen) < 1e-4, (
                f"Bandera={bandera}: overround={overround:.6f} ≠ margen={margen:.6f}"
            )

    def test_cuotas_mayor_que_uno(self):
        """Todas las cuotas deben ser mayores que 1.0."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = [0.70, 0.20, 0.10]   # favorito claro

        for bandera in ["VERDE", "ROJO"]:
            res = mc.calcular_cuotas(probs, bandera)
            for cuota in res["cuotas"]:
                assert cuota > 1.0, f"Cuota ≤ 1.0: {cuota}"

    # ------------------------------------------------------------------
    # Test: alpha y Power Method
    # ------------------------------------------------------------------

    def test_alpha_entre_cero_y_uno(self):
        """
        El alpha encontrado para margen > 0 debe estar en (0, 1).
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = np.array([0.50, 0.30, 0.20])

        for margen in [0.045, 0.070, 0.095, 0.120]:
            alpha = mc.encontrar_alpha_para_margen(probs, margen)
            assert 0.0 < alpha < 1.0, (
                f"Alpha fuera de (0,1): alpha={alpha} para margen={margen}"
            )

    def test_power_method_suma_probs_implicitas(self):
        """
        Σ p_i^alpha debe ser ≈ 1 + margen (propiedad central del Power Method).
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = np.array([0.45, 0.30, 0.25])
        margen = 0.07

        alpha = mc.encontrar_alpha_para_margen(probs, margen)
        suma = float(np.sum(probs ** alpha))

        assert abs(suma - (1.0 + margen)) < 1e-6, (
            f"Σp^alpha={suma:.8f}, esperado {1+margen:.8f}"
        )

    # ------------------------------------------------------------------
    # Test: validar_cuotas
    # ------------------------------------------------------------------

    def test_validar_cuotas_correctas(self):
        """Cuotas generadas por calcular_cuotas deben pasar validación."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        res = mc.calcular_cuotas([0.45, 0.30, 0.25], "VERDE")
        val = mc.validar_cuotas(res["cuotas"])

        assert val["valido"] is True, f"Cuotas válidas fallaron: {val['errores']}"
        assert val["sin_arbitraje"] is True
        assert val["cuotas_validas"] is True

    def test_validar_cuotas_invalidas(self):
        """Cuotas con arbitraje (suma inv < 1) deben fallar validación."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        # Cuotas con suma 1/cuota < 1 → oportunidad de arbitraje
        cuotas_arb = [3.0, 4.0, 5.0]  # Σ(1/c) = 0.333+0.25+0.2 = 0.783 < 1
        val = mc.validar_cuotas(cuotas_arb)
        assert val["sin_arbitraje"] is False
        assert val["valido"] is False
        assert len(val["errores"]) > 0

    # ------------------------------------------------------------------
    # Test: calcular_mercado_1x2
    # ------------------------------------------------------------------

    def test_overround_consistente_1x2(self):
        """Overround en mercado 1X2 debe ser ≈ margen total configurado."""
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        probs = {"local": 0.45, "empate": 0.28, "visitante": 0.27}
        res = mc.calcular_mercado_1x2(probs, "AMARILLO")

        assert abs(res["overround"] - res["margen_total"]) < 1e-4
        # Overround para AMARILLO debe ser ≈ 7%
        assert abs(res["margen_total"] - 0.070) < 1e-9

    def test_cuota_justa_sin_margen_extra(self):
        """
        Cuota justa (1/prob) debe ser menor que la cuota con margen.
        La cuota con margen = 1/p_tilde > 1/p (ya que p_tilde < p para alpha < 1).
        """
        from motor.cuotas import MotorCuotas

        mc = MotorCuotas(_CONFIG_CUOTAS)
        p = 0.40
        res = mc.calcular_cuota(p, "VERDE")

        cuota_justa = res["cuota_justa"]         # 1/p = 2.5
        cuota_con_margen = res["cuota"]          # < cuota_justa

        assert cuota_con_margen < cuota_justa, (
            f"Cuota con margen ({cuota_con_margen}) debe ser < cuota justa ({cuota_justa})"
        )
        assert abs(cuota_justa - 1.0 / p) < 1e-4
