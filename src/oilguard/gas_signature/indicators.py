from math import log1p, sqrt


def derive(values: tuple[float, ...]) -> tuple[float, ...]:
    """从油样单原始读数生成五个模型轴。"""
    hydrogen, methane, ethylene, load, oil_temp, water = values
    adjusted_load = 0.48 + load / 128.0
    gas_total = max(1.0, hydrogen + methane + ethylene)
    offset = max(-12.0, oil_temp - 45.0)
    hydrogen_rate = log1p(hydrogen / adjusted_load)
    ethylene_heat = log1p(ethylene / max(0.38, 1.0 + offset / 68.0))
    wet_reading = water * (1.0 + offset / 150.0)
    methane_share = methane / gas_total
    stress = sqrt(ethylene * hydrogen) / (0.6 + load / 115.0)
    return hydrogen_rate, ethylene_heat, wet_reading, methane_share, stress
