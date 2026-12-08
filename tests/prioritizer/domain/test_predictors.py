import pytest

from prioritizer.domain.config import PredictorModel, PredictorSpec
from prioritizer.domain.forecasting import (
    EwmaPredictor,
    HoltPredictor,
    NaivePredictor,
    build_predictor,
    forecast,
)


def test_naive_repeats_the_last_value() -> None:
    assert NaivePredictor().predict([0.2, 0.5, 0.7]) == 0.7


def test_ewma_weights_recent_values_by_lambda() -> None:
    predicted = EwmaPredictor(lam=0.5).predict([0.0, 1.0, 1.0])

    assert predicted == pytest.approx(0.75)


def test_ewma_with_lambda_one_is_naive() -> None:
    assert EwmaPredictor(lam=1.0).predict([0.1, 0.4, 0.9]) == pytest.approx(0.9)


def test_holt_extrapolates_a_linear_trend() -> None:
    predicted = HoltPredictor(alpha=0.5, beta=0.5).predict([0.1, 0.2, 0.3, 0.4])

    assert predicted == pytest.approx(0.5)


def test_holt_on_a_flat_series_stays_flat() -> None:
    assert HoltPredictor(alpha=0.3, beta=0.1).predict([0.4, 0.4, 0.4]) == pytest.approx(0.4)


def test_build_predictor_uses_params_or_defaults() -> None:
    ewma = build_predictor(PredictorSpec(PredictorModel.EWMA, {"lambda": 0.3}))
    holt = build_predictor(PredictorSpec(PredictorModel.HOLT))

    assert isinstance(ewma, EwmaPredictor) and ewma.lam == 0.3
    assert isinstance(holt, HoltPredictor) and (holt.alpha, holt.beta) == (0.5, 0.3)
    assert isinstance(build_predictor(PredictorSpec()), NaivePredictor)


def test_fewer_than_three_months_fall_back_to_naive() -> None:
    result = forecast([0.1, 0.9], HoltPredictor(alpha=0.5, beta=0.5))

    assert result.value == 0.9
    assert result.fell_back


def test_three_months_use_the_model() -> None:
    result = forecast([0.0, 1.0, 1.0], EwmaPredictor(lam=0.5))

    assert result.value == pytest.approx(0.75)
    assert not result.fell_back


def test_naive_never_counts_as_a_fallback() -> None:
    assert not forecast([0.3], NaivePredictor()).fell_back


def test_forecasts_are_clamped_to_unit_range() -> None:
    assert forecast([0.6, 0.8, 1.0], HoltPredictor(alpha=0.9, beta=0.9)).value == 1.0
    assert forecast([0.4, 0.2, 0.0], HoltPredictor(alpha=0.9, beta=0.9)).value == 0.0


def test_an_empty_history_cannot_be_forecast() -> None:
    with pytest.raises(ValueError):
        forecast([], NaivePredictor())
