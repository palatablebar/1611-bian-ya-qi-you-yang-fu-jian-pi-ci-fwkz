from ..gas_signature.contracts import Prepared
from .contracts import Disposition, Draft


def interpret(resolved: Prepared, value: float, uncertainty: float) -> Draft:
    probe = resolved.record

    def block(reason: str) -> Draft:
        return Draft(resolved,Disposition.MANUAL,0,0,1,0,0,reason,'')

    def normal(reason: str) -> Draft:
        return Draft(resolved,Disposition.NORMAL,0,0,1,0,0,reason,'')

    def proposal(qty: int, priority: float, minutes: int, reason: str, resource: str,
                 *, minimum: int | None = None, unit: int = 1) -> Draft:
        return Draft(resolved,Disposition.BOOKED,qty,qty if minimum is None else minimum,
                     unit,priority,minutes,reason,resource)

    hydrogen, methane, ethylene, load, temperature, water = resolved.raw
    if probe.window < 30 or probe.window > 220:
        return block('样瓶送达时间不符')
    if hydrogen + methane + ethylene < 58.0 and water < 16:
        return normal('当班三气总量及微水均在观察区')
    paired_retest = 2 if water >= 23 and ethylene >= 24 else 1
    anomaly = value >= 0.53 or water >= 24 or ethylene / max(1, methane) >= 1.5
    if not anomaly:
        return normal('组合气体指纹未进入复检区')
    retention = max(0.0, 1.0 - probe.window / 200)
    return proposal(paired_retest, value * 75 + retention * 30 + max(0, water-18), 24,
                    '保留同封签样瓶及微水复测能力', '样瓶柜')
