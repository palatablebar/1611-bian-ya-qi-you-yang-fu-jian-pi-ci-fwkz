from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ValidationPoint:
    key: str
    region: str
    day: int
    estimate: float
    observed: float
    confirmed: bool


@dataclass(frozen=True, slots=True)
class Block:
    end: float
    count: int
    positive: float

    @property
    def fraction(self) -> float:
        return self.positive / self.count


@dataclass(frozen=True, slots=True)
class Adjustment:
    name: str
    buckets: tuple[Block, ...]
    radius: float
    samples: int
    native_scale: bool

    def apply(self, value: float) -> float:
        if not self.buckets:
            return value
        previous = None
        for current in self.buckets:
            if value <= current.end:
                if previous is None or current.end <= previous.end:
                    return current.fraction
                weight = (value - previous.end) / (current.end - previous.end)
                return (1-weight)*previous.fraction + weight*current.fraction
            previous = current
        return self.buckets[-1].fraction

    def interval(self, prediction: float) -> tuple[float, float]:
        threshold = prediction + self.radius
        if not self.native_scale:
            threshold = min(1., threshold)
        return max(0., prediction - self.radius), threshold


@dataclass(frozen=True, slots=True)
class RegionalAdjustment:
    region: str
    adjustment: Adjustment
    samples: int
    positives: int
    forward_samples: int
    regional_error: float | None
    unified_error: float | None
    adopted: bool
    reason: str

    def basis(self) -> dict:
        blocks = ([{'through': b.end, 'risk': b.fraction, 'weight': b.count}
                   for b in self.adjustment.buckets] if self.adopted else [])
        return {'region': self.region, 'adopted': self.adopted, 'reason': self.reason,
                'samples': self.samples, 'positives': self.positives,
                'forward_samples': self.forward_samples,
                'regional_error': None if self.regional_error is None else round(self.regional_error, 5),
                'unified_error': None if self.unified_error is None else round(self.unified_error, 5),
                'calibration_blocks': blocks}

    def note(self, origin: str) -> dict:
        return {'calibration_origin': 'regional_forward_replay' if self.adopted else origin,
                'adjustment': self.adjustment.name if self.adopted else None,
                'regional_calibration': self.adopted, 'calibration_samples': self.samples,
                'forward_replay_samples': self.forward_samples,
                'reason': self.reason}


@dataclass(frozen=True, slots=True)
class Validation:
    adjustment: Adjustment
    holdout_metrics: dict
    regions: dict
    excluded: tuple[tuple[str, int], ...]
    points: tuple[ValidationPoint, ...]
    calibration_origin: str
    window_population: int
    rolling_keys: tuple[str, ...]
    regional: tuple[RegionalAdjustment, ...] = ()
    forward_excluded: tuple[str, ...] = ()

    def adjustment_for(self, region: str) -> Adjustment:
        for entry in self.regional:
            if entry.adopted and entry.region == region:
                return entry.adjustment
        return self.adjustment

    def note(self, region: str) -> dict:
        for entry in self.regional:
            if entry.region == region:
                return entry.note(self.calibration_origin)
        return {'calibration_origin': self.calibration_origin, 'adjustment': None,
                'regional_calibration': False, 'calibration_samples': self.adjustment.samples,
                'forward_replay_samples': 0, 'reason': '片区尚无前向回放证据，沿用统一校准'}

    def report(self) -> dict:
        return {'adjustment': self.adjustment.name, 'calibration_count': self.adjustment.samples, 'calibration_origin': self.calibration_origin,
                'calibration_window_population':self.window_population, 'rolling_sample_count':len(self.rolling_keys),
                'radius': self.adjustment.radius,
                'calibration_blocks': [{'through': b.end, 'risk': b.fraction, 'weight': b.count}
                                       for b in self.adjustment.buckets],
                'regional_calibration': [entry.basis() for entry in self.regional],
                'forward_excluded': list(self.forward_excluded),
                'holdout': self.holdout_metrics, 'regions': self.regions,
                'excluded': dict(self.excluded)}
