from datetime import date, timedelta

from app.models.pricing_strategies import (
    PricingProcessor,
    PricingStrategyFactory,
)


def test_standard_pricing_adds_ten_percent_tax():
    strategy = PricingStrategyFactory.select(
        date(2026, 12, 21), date(2026, 12, 22), occupancy_ratio=0.20
    )
    breakdown = PricingProcessor(strategy).calculate(10000.0, 2000.0)

    assert strategy.rule == "standard"
    assert breakdown.surcharge == 0.0
    assert breakdown.tax == 1200.0
    assert breakdown.total == 13200.0


def test_weekend_pricing_applies_room_surcharge():
    strategy = PricingStrategyFactory.select(
        date(2026, 12, 25), date(2026, 12, 27), occupancy_ratio=0.20
    )
    breakdown = PricingProcessor(strategy).calculate(24000.0, 0.0)

    assert strategy.rule == "weekend"
    assert breakdown.surcharge == 3600.0
    assert breakdown.tax == 2760.0
    assert breakdown.total == 30360.0


def test_peak_occupancy_pricing_applies_surge():
    strategy = PricingStrategyFactory.select(
        date(2026, 12, 21), date(2026, 12, 22), occupancy_ratio=0.80
    )
    breakdown = PricingProcessor(strategy).calculate(10000.0, 0.0)

    assert strategy.rule == "peak_occupancy"
    assert breakdown.surcharge == 2500.0
    assert breakdown.tax == 1250.0
    assert breakdown.total == 13750.0
