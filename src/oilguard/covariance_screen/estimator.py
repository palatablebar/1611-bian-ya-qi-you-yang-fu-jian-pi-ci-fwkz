from dataclasses import dataclass
from math import log1p
import numpy as np

from .contracts import LearningRow, Probe


@dataclass(frozen=True)
class DissolvedGasReference:
    center: np.ndarray
    precision: np.ndarray
    group_centers: dict[str, np.ndarray]
    trimmed: int
    condition: float
    gas_reference: np.ndarray
    mixing: float

    def radical_distance(self, probe: Probe) -> float:
        location = self.group_centers.get(probe.region, self.center)
        residual = np.asarray(probe.standard) - location
        return max(0.0,float(residual @ self.precision @ residual))

    def signed_gas_stress(self, probe: Probe) -> float:
        hydrogen, methane, ethylene, load, temperature, water = probe.raw
        relative_hydrogen,relative_ethylene = (np.array([hydrogen,ethylene])-self.gas_reference[0])/self.gas_reference[1]
        thermal_signature=max(0,.67*relative_hydrogen+.78*relative_ethylene)
        unladen_moisture=max(0,water-21)/14 * max(0,(72-load)/53)
        return max(thermal_signature,unladen_moisture)

    def predict(self, probe: Probe) -> float:
        return self.mixing*self.signed_gas_stress(probe)+(1-self.mixing)*log1p(self.radical_distance(probe))

    def describe(self) -> dict:
        return {'global_center': self.center.tolist(), 'retained_oil_samples': self.trimmed,
                'covariance_condition': self.condition, 'reference_stations': sorted(self.group_centers),
                'quadratic_precision': self.precision.tolist(),'dissolved_gas_reference':self.gas_reference.tolist(),
                'physical_gas_weight':self.mixing}


def fit_estimator(rows: tuple[LearningRow, ...]) -> DissolvedGasReference:
    readings = np.asarray([record.probe.standard for record in rows])
    center = np.median(readings, axis=0)
    radial_deviation = np.sum(np.minimum(9.0, (readings - center) ** 2), axis=1)
    ordered_indices = np.argsort(radial_deviation, kind='stable')
    retained_indices = ordered_indices[:max(9, round(len(rows) * .79))]
    controls = readings[retained_indices]
    center = controls.mean(axis=0)
    residual = controls - center
    covariance = residual.T @ residual / max(1, len(controls)-1)
    diagonal = np.diag(np.maximum(.08, np.diag(covariance)))
    covariance = covariance * .73 + diagonal * .27 + np.eye(readings.shape[1]) * .09
    precision = np.linalg.inv(covariance)
    groups = sorted({record.probe.region for record in rows})
    stations = {}
    for station in groups:
        selected = [k for k in retained_indices if rows[k].probe.region == station]
        if len(selected) >= 5:
            local = readings[selected].mean(axis=0)
            stations[station] = (len(selected) * local + 9 * center) / (len(selected) + 9)
    reactive = np.asarray([(row.probe.raw[0],row.probe.raw[2]) for row in rows])
    reference_range=np.maximum(1.,np.quantile(reactive,.75,axis=0)-np.quantile(reactive,.25,axis=0))
    physical=np.stack((np.median(reactive,axis=0),reference_range))
    return DissolvedGasReference(center, precision, stations, len(controls), float(np.linalg.cond(covariance)),physical,.92)
