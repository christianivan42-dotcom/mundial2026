# -*- coding: utf-8 -*-
"""Ejecuta el pipeline completo: analisis historico -> backtest -> simulacion 2026."""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from analizar_historia import analizar
from validar_retro import validar
from simular_2026 import main as simular

if __name__ == "__main__":
    print("=== 1/3 Analisis historico (2014, 2018, 2022) ===")
    ctx = analizar()
    print("=== 2/3 Validacion retro (backtest) ===")
    validar(ctx)
    print("=== 3/3 Simulacion Mundial 2026 ===")
    simular(ctx)
    print("\nListo. Reportes en la carpeta 'reports'.")
