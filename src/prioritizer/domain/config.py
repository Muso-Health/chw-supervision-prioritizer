from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from prioritizer.domain.errors import InvalidConfig

SLOTS = tuple(f"i{n}" for n in range(1, 17))
POOL_LEVELS = ("c10_site_uuid", "c20_health_area_uuid", "c30_supervisor_area_uuid")
DIRECTIONS = ("higher_is_need", "lower_is_need")


class Normalization(StrEnum):
    PERCENTILE = "percentile"
    DIRECT = "direct"


class PredictorModel(StrEnum):
    NAIVE = "naive"
    EWMA = "ewma"
    HOLT = "holt"


PREDICTOR_PARAMS: dict[PredictorModel, tuple[str, ...]] = {
    PredictorModel.NAIVE: (),
    PredictorModel.EWMA: ("lambda",),
    PredictorModel.HOLT: ("alpha", "beta"),
}


@dataclass(frozen=True, slots=True)
class IdentityParams:
    """The slot value itself is the raw value."""


@dataclass(frozen=True, slots=True)
class ReaccreditationParams:
    """The slot is the exam score; `months_since_slot` holds the months since the exam."""

    months_since_slot: str
    pass_threshold: float
    min_score: float
    max_score: float
    half_life_months: float = 3.0
    gap: tuple[float, float] = (0.4, 0.6)


@dataclass(frozen=True, slots=True)
class ObjectiveParams:
    """The slot is the monthly objective-evaluation score out of `max_score`."""

    max_score: float


@dataclass(frozen=True, slots=True)
class FeedbackParams:
    """The slot is sum(conf * neg) of on-topic comments; `confidence_slot` holds sum(conf).
    Without `prior`, the pool's pooled rate of the month is the prior."""

    confidence_slot: str
    alpha: float = 4.0
    prior: float | None = None


TransformParams = IdentityParams | ReaccreditationParams | ObjectiveParams | FeedbackParams


@dataclass(frozen=True, slots=True)
class ComponentSpec:
    slot: str
    indicator_id: str
    criterion: str
    weight: float
    normalization: Normalization
    params: Mapping[str, Any] = field(default_factory=dict)
    transform: TransformParams = field(default_factory=IdentityParams)

    @property
    def direction(self) -> str:
        return str(self.params.get("direction", "higher_is_need"))


@dataclass(frozen=True, slots=True)
class PredictorSpec:
    model: PredictorModel = PredictorModel.NAIVE
    params: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class PrioritizerConfig:
    config_version: str
    components: tuple[ComponentSpec, ...]
    peer_pool_level: str = "c10_site_uuid"
    predictor: PredictorSpec = field(default_factory=PredictorSpec)

    @property
    def criteria(self) -> tuple[str, ...]:
        return tuple(c.criterion for c in self.components)

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> "PrioritizerConfig":
        if not isinstance(data, Mapping):
            raise InvalidConfig(("config must be a JSON object",))
        errors: list[str] = []
        version = data.get("config_version")
        if not isinstance(version, str | int) or isinstance(version, bool) or str(version) == "":
            errors.append("config_version: required non-empty string")
        level = data.get("peer_pool_level", "c10_site_uuid")
        if level not in POOL_LEVELS:
            errors.append(f"peer_pool_level: one of {', '.join(POOL_LEVELS)}")
        predictor = _predictor(data.get("predictor", {}), errors)
        components = _components(data.get("components"), errors)
        if errors:
            raise InvalidConfig(tuple(errors))
        return cls(
            config_version=str(version),
            components=components,
            peer_pool_level=str(level),
            predictor=predictor,
        )


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def _predictor(raw: Any, errors: list[str]) -> PredictorSpec:
    if not isinstance(raw, Mapping):
        errors.append("predictor: must be an object")
        return PredictorSpec()
    try:
        model = PredictorModel(raw.get("model", PredictorModel.NAIVE.value))
    except ValueError:
        errors.append(f"predictor.model: one of {', '.join(m.value for m in PredictorModel)}")
        return PredictorSpec()
    params_raw = raw.get("params") or {}
    if not isinstance(params_raw, Mapping):
        errors.append("predictor.params: must be an object")
        return PredictorSpec(model)
    params: dict[str, float] = {}
    for name in PREDICTOR_PARAMS[model]:
        if name not in params_raw:
            continue
        value = _number(params_raw[name])
        if value is None or not 0 < value <= 1:
            errors.append(f"predictor.params.{name}: a number in (0, 1]")
        else:
            params[name] = value
    return PredictorSpec(model, params)


def _components(raw: Any, errors: list[str]) -> tuple[ComponentSpec, ...]:
    if not isinstance(raw, list) or not raw:
        errors.append("components: a non-empty list")
        return ()
    parsed: list[ComponentSpec] = []
    seen: set[str] = set()
    slots: set[str] = set()
    for index, item in enumerate(raw):
        where = f"components[{index}]"
        if not isinstance(item, Mapping):
            errors.append(f"{where}: must be an object")
            continue
        spec = _component(where, item, errors)
        if spec is None:
            continue
        if spec.criterion in seen:
            errors.append(f"{where}: duplicate criterion {spec.criterion!r}")
        seen.add(spec.criterion)
        if spec.slot in slots:
            errors.append(f"{where}: duplicate slot {spec.slot!r}")
        slots.add(spec.slot)
        parsed.append(spec)
    return tuple(parsed)


def _text(where: str, item: Mapping[str, Any], key: str, errors: list[str]) -> str:
    value = item.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{where}.{key}: required non-empty string")
        return ""
    return value


def _component(where: str, item: Mapping[str, Any], errors: list[str]) -> ComponentSpec | None:
    before = len(errors)
    slot = item.get("slot")
    if slot not in SLOTS:
        errors.append(f"{where}.slot: one of i1..i16")
    indicator_id = _text(where, item, "indicator_id", errors)
    criterion = _text(where, item, "criterion", errors)
    weight = _number(item.get("weight"))
    if weight is None or not 0 <= weight <= 1:
        errors.append(f"{where}.weight: a number from 0 to 1")
    try:
        normalization = Normalization(str(item.get("normalization")))
    except ValueError:
        errors.append(f"{where}.normalization: percentile or direct")
        normalization = Normalization.DIRECT
    params = item.get("params") or {}
    if not isinstance(params, Mapping):
        errors.append(f"{where}.params: must be an object")
        params = {}
    elif params.get("direction", "higher_is_need") not in DIRECTIONS:
        errors.append(f"{where}.params.direction: one of {', '.join(DIRECTIONS)}")
    transform = _transform(f"{where}.params", params, errors)
    if len(errors) > before or weight is None or transform is None:
        return None
    return ComponentSpec(
        slot=str(slot),
        indicator_id=indicator_id,
        criterion=criterion,
        weight=weight,
        normalization=normalization,
        params=dict(params),
        transform=transform,
    )


def _param_number(
    where: str,
    params: Mapping[str, Any],
    key: str,
    errors: list[str],
    *,
    default: float | None = None,
    positive: bool = False,
) -> float | None:
    raw = params.get(key, default)
    value = _number(raw)
    if value is None or (positive and value <= 0):
        errors.append(f"{where}.{key}: {'a positive number' if positive else 'a number'}")
        return None
    return value


def _param_slot(where: str, params: Mapping[str, Any], key: str, errors: list[str]) -> str:
    value = params.get(key)
    if value not in SLOTS:
        errors.append(f"{where}.{key}: one of i1..i16")
        return ""
    return str(value)


def _transform(where: str, params: Mapping[str, Any], errors: list[str]) -> TransformParams | None:
    kind = params.get("transform", "identity")
    before = len(errors)
    if kind == "identity":
        return IdentityParams()
    if kind == "reaccreditation":
        months_slot = _param_slot(where, params, "months_since_slot", errors)
        threshold = _param_number(where, params, "pass_threshold", errors)
        low = _param_number(where, params, "min_score", errors)
        high = _param_number(where, params, "max_score", errors)
        half_life = _param_number(
            where, params, "half_life_months", errors, default=3.0, positive=True
        )
        gap = _gap(where, params.get("gap", [0.4, 0.6]), errors)
        if threshold is None or low is None or high is None or half_life is None:
            return None
        if not low < threshold <= high:
            errors.append(f"{where}.pass_threshold: within (min_score, max_score]")
        if len(errors) > before:
            return None
        return ReaccreditationParams(
            months_since_slot=months_slot,
            pass_threshold=threshold,
            min_score=low,
            max_score=high,
            half_life_months=half_life,
            gap=gap,
        )
    if kind == "objective":
        max_score = _param_number(where, params, "max_score", errors, positive=True)
        return None if max_score is None else ObjectiveParams(max_score=max_score)
    if kind == "feedback":
        confidence_slot = _param_slot(where, params, "confidence_slot", errors)
        alpha = _param_number(where, params, "alpha", errors, default=4.0, positive=True)
        prior = None
        if params.get("prior") is not None:
            prior = _param_number(where, params, "prior", errors)
            if prior is not None and not 0 <= prior <= 1:
                errors.append(f"{where}.prior: a number in [0, 1]")
        if len(errors) > before or alpha is None:
            return None
        return FeedbackParams(confidence_slot=confidence_slot, alpha=alpha, prior=prior)
    errors.append(f"{where}.transform: identity, reaccreditation, objective or feedback")
    return None


def _gap(where: str, raw: Any, errors: list[str]) -> tuple[float, float]:
    values = [_number(v) for v in raw] if isinstance(raw, list) else []
    if len(values) != 2 or None in values:
        errors.append(f"{where}.gap: [low, high] with 0 <= low <= high <= 1")
        return (0.4, 0.6)
    low, high = values[0], values[1]
    assert low is not None and high is not None
    if not 0 <= low <= high <= 1:
        errors.append(f"{where}.gap: [low, high] with 0 <= low <= high <= 1")
    return (low, high)
