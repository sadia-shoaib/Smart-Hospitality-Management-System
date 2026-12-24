"""Static pricing catalog (Model layer reference data)."""
from __future__ import annotations

ROOM_RATES = {"single": 8000.0, "double": 12000.0, "suite": 25000.0}

# pricing: "per_night" multiplies by nights, "flat" is charged once per stay.
ADD_ON_CATALOG = {
    "breakfast":      {"price": 1200.0, "pricing": "per_night", "description": "Daily breakfast buffet"},
    "extra_bed":      {"price": 1800.0, "pricing": "per_night", "description": "Rollaway bed"},
    "airport_pickup": {"price": 2500.0, "pricing": "flat",      "description": "Airport transfer"},
    "late_checkout":  {"price": 2000.0, "pricing": "flat",      "description": "Checkout until 4 PM"},
    "spa":            {"price": 6000.0, "pricing": "flat",      "description": "Spa session"},
}


def add_on_cost(name: str, nights: int) -> float:
    item = ADD_ON_CATALOG[name]
    return item["price"] * (nights if item["pricing"] == "per_night" else 1)
