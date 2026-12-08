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
class ComponentSpec:
    slot: str
    indicator_id: str
    criterion: str
    weight: float
    normalization: Normalization
    params: Mapping[str, Any] = field(default_factory=dict)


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
    if weight is None or weight <= 0:
        errors.append(f"{where}.weight: a positive number")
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
    if len(errors) > before or weight is None:
        return None
    return ComponentSpec(
        slot=str(slot),
        indicator_id=indicator_id,
        criterion=criterion,
        weight=weight,
        normalization=normalization,
        params=dict(params),
    )
