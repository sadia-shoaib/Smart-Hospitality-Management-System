"""
[PATTERN: Strategy] Payment processing.

WHY Strategy: Cash-on-Delivery, Card and Online payments are interchangeable algorithms behind
one interface (validate -> pay -> refund). The Facade picks one at runtime from the request and
never contains `if method == "card": ...` branches. Adding Apple Pay = one new class + one
registry entry; nothing else changes (Open/Closed Principle).

All gateways here are SIMULATED. Magic values for demos/tests:
  * card numbers ending in 0002 are declined
  * online token "fail" is declined
"""
from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date
from typing import Dict, Optional, Type

from app.models.booking_state import PAID, PENDING_COLLECTION
from app.models.errors import PaymentValidationError


@dataclass
class PaymentResult:
    """Value object returned by every strategy."""
    success: bool
    status: str                      # PAID | PENDING_COLLECTION | FAILED | REFUNDED | VOID
    reference: Optional[str]
    message: str


class PaymentStrategy(ABC):
    """[Strategy] The common interface every concrete payment algorithm implements."""

    method: str = "abstract"
    requires_settlement_on_arrival = False

    @abstractmethod
    def validate(self, details: dict) -> None:
        """Raise PaymentValidationError if the method-specific details are malformed."""

    @abstractmethod
    def pay(self, amount: float, details: dict) -> PaymentResult:
        """Execute the payment (or promise to pay)."""

    @abstractmethod
    def refund(self, reference: Optional[str], amount: float) -> PaymentResult:
        """Reverse a previous payment."""

    def settle(self, amount: float, reference: Optional[str]) -> PaymentResult:
        """Only for methods that collect later (COD). Default: nothing to settle."""
        raise NotImplementedError


class CashOnDeliveryStrategy(PaymentStrategy):
    """[Strategy] Concrete: nothing is charged now; cash is collected at check-in."""
    method = "cash_on_delivery"
    requires_settlement_on_arrival = True

    def validate(self, details):
        pass  # no details needed

    def pay(self, amount, details):
        return PaymentResult(True, PENDING_COLLECTION, f"COD-{uuid.uuid4().hex[:10]}",
                             f"Rs {amount:.2f} will be collected in cash at check-in")

    def settle(self, amount, reference):
        return PaymentResult(True, PAID, reference, f"Rs {amount:.2f} collected in cash at the front desk")

    def refund(self, reference, amount):
        return PaymentResult(True, "VOID", reference, "No cash was collected; nothing to refund")


class CardStrategy(PaymentStrategy):
    """[Strategy] Concrete: credit/debit card with Luhn + expiry + CVV validation."""
    method = "card"

    def validate(self, d):
        number = (d.get("card_number") or "").replace(" ", "")
        if not (number.isdigit() and 13 <= len(number) <= 19 and self._luhn_ok(number)):
            raise PaymentValidationError("Invalid card number")
        if not (d.get("card_holder") or "").strip():
            raise PaymentValidationError("card_holder is required")
        if not ((d.get("cvv") or "").isdigit() and len(d["cvv"]) in (3, 4)):
            raise PaymentValidationError("Invalid CVV")
        self._check_expiry(d.get("expiry") or "")

    def pay(self, amount, d):
        number = d["card_number"].replace(" ", "")
        if number.endswith("0002"):
            return PaymentResult(False, "FAILED", None, "Card declined by issuer")
        return PaymentResult(True, PAID, f"CARD-{uuid.uuid4().hex[:10]}",
                             f"Charged Rs {amount:.2f} to card ending {number[-4:]}")

    def refund(self, reference, amount):
        return PaymentResult(True, "REFUNDED", reference, f"Refunded Rs {amount:.2f} to original card")

    @staticmethod
    def _luhn_ok(number: str) -> bool:
        total = 0
        for i, ch in enumerate(reversed(number)):
            n = int(ch)
            if i % 2 == 1:
                n = n * 2 - 9 if n * 2 > 9 else n * 2
            total += n
        return total % 10 == 0

    @staticmethod
    def _check_expiry(expiry: str) -> None:
        try:
            mm, yy = expiry.split("/")
            month, year = int(mm), 2000 + int(yy)
            assert 1 <= month <= 12
        except Exception:
            raise PaymentValidationError("expiry must be MM/YY")
        today = date.today()
        if (year, month) < (today.year, today.month):
            raise PaymentValidationError("Card has expired")


class OnlinePaymentStrategy(PaymentStrategy):
    """[Strategy] Concrete: wallet / online gateway using a provider + token."""
    method = "online"
    PROVIDERS = {"paypal", "stripe", "jazzcash", "easypaisa"}

    def validate(self, d):
        if (d.get("provider") or "").lower() not in self.PROVIDERS:
            raise PaymentValidationError(f"provider must be one of {sorted(self.PROVIDERS)}")
        if not (d.get("token") or "").strip():
            raise PaymentValidationError("token is required")

    def pay(self, amount, d):
        if d["token"] == "fail":
            return PaymentResult(False, "FAILED", None, "Online payment rejected by provider")
        provider = d["provider"].lower()
        return PaymentResult(True, PAID, f"ONL-{provider[:3].upper()}-{uuid.uuid4().hex[:8]}",
                             f"Paid Rs {amount:.2f} via {provider}")

    def refund(self, reference, amount):
        return PaymentResult(True, "REFUNDED", reference, f"Refunded Rs {amount:.2f} via online provider")


class PaymentStrategyFactory:
    """Registry that maps a request's `method` string to a Strategy (keeps the Facade branch-free)."""
    _registry: Dict[str, Type[PaymentStrategy]] = {
        CashOnDeliveryStrategy.method: CashOnDeliveryStrategy,
        CardStrategy.method: CardStrategy,
        OnlinePaymentStrategy.method: OnlinePaymentStrategy,
    }

    @classmethod
    def create(cls, method: str) -> PaymentStrategy:
        try:
            return cls._registry[method]()
        except KeyError:
            raise PaymentValidationError(f"Unknown payment method '{method}'")


class PaymentProcessor:
    """
    [PATTERN: Strategy] The *Context*. It is handed a strategy and simply delegates to it.
    The strategy can be swapped at runtime with set_strategy().
    """

    def __init__(self, strategy: PaymentStrategy):
        self._strategy = strategy

    def set_strategy(self, strategy: PaymentStrategy) -> None:
        self._strategy = strategy

    @property
    def strategy(self) -> PaymentStrategy:
        return self._strategy

    def execute(self, amount: float, details: dict) -> PaymentResult:
        self._strategy.validate(details)
        return self._strategy.pay(amount, details)

    def refund(self, reference: Optional[str], amount: float) -> PaymentResult:
        return self._strategy.refund(reference, amount)

    def settle(self, amount: float, reference: Optional[str]) -> PaymentResult:
        return self._strategy.settle(amount, reference)
