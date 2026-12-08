from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from prioritizer.domain.config import PredictorModel, PredictorSpec

MIN_HISTORY = 3


class Predictor(Protocol):
    def predict(self, history: Sequence[float]) -> float:
        """The next value of a non-empty series, oldest first."""
        ...


@dataclass(frozen=True, slots=True)
class NaivePredictor:
    def predict(self, history: Sequence[float]) -> float:
        return history[-1]


@dataclass(frozen=True, slots=True)
class EwmaPredictor:
    lam: float = 0.5

    def predict(self, history: Sequence[float]) -> float:
        smoothed = history[0]
        for value in history[1:]:
            smoothed = self.lam * value + (1 - self.lam) * smoothed
        return smoothed


@dataclass(frozen=True, slots=True)
class HoltPredictor:
    alpha: float = 0.5
    beta: float = 0.3

    def predict(self, history: Sequence[float]) -> float:
        level = history[0]
        trend = history[1] - history[0] if len(history) > 1 else 0.0
        for value in history[1:]:
            previous = level
            level = self.alpha * value + (1 - self.alpha) * (level + trend)
            trend = self.beta * (level - previous) + (1 - self.beta) * trend
        return level + trend


def build_predictor(spec: PredictorSpec) -> Predictor:
    if spec.model is PredictorModel.EWMA:
        return EwmaPredictor(lam=spec.params.get("lambda", 0.5))
    if spec.model is PredictorModel.HOLT:
        return HoltPredictor(alpha=spec.params.get("alpha", 0.5), beta=spec.params.get("beta", 0.3))
    return NaivePredictor()


@dataclass(frozen=True, slots=True)
class Forecast:
    value: float
    fell_back: bool


def forecast(history: Sequence[float], predictor: Predictor) -> Forecast:
    """The predictor's next value in [0, 1]; with fewer than 3 points, naive."""
    if not history:
        raise ValueError("cannot forecast an empty history")
    if len(history) < MIN_HISTORY and not isinstance(predictor, NaivePredictor):
        return Forecast(history[-1], fell_back=True)
    return Forecast(min(1.0, max(0.0, predictor.predict(history))), fell_back=False)
