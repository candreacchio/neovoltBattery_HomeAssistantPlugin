"""Validation logic for ByteWatt data.

Realtime power payloads are validated before they are published: a
transient all-zero response with a jumped SOC (upstream issue #39,
SOC 100 -> 0 for one poll) must never replace last-known-good data.
"""
import logging
import math
from typing import Any, Dict, Optional, Tuple

_LOGGER = logging.getLogger(__name__)

_REALTIME_POWER_KEYS = ("pbat", "ppv", "pload", "pgrid")


def _as_float(value: Any) -> Optional[float]:
    """Return a finite float for numeric input, else None."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def is_plausible_realtime(
    data: Dict[str, Any], last_soc: Optional[float] = None
) -> Tuple[bool, Optional[str]]:
    """Whether a getLastPowerData payload is safe to publish.

    Rejects missing/out-of-range SOC and the transient-zero failure mode:
    every realtime power at exactly zero while SOC jumps by more than
    20 points from the last known SOC.
    """
    if not isinstance(data, dict) or not data:
        return False, "No data provided"

    soc = _as_float(data.get("soc"))
    if soc is None:
        return False, "Missing or non-numeric SOC value"
    if soc < 0 or soc > 100:
        return False, f"Invalid SOC value: {soc}"

    present = [
        value
        for value in (_as_float(data.get(key)) for key in _REALTIME_POWER_KEYS)
        if value is not None
    ]
    previous = _as_float(last_soc)
    if (
        present
        and all(value == 0 for value in present)
        and previous is not None
        and abs(soc - previous) > 20
    ):
        return False, "All-zero realtime powers with large SOC jump"

    return True, None


def daily_discharge_value(direct: Any, derived: Optional[float] = None) -> float:
    """Daily discharged kWh: prefer the direct API value, clamp the fallback.

    The derived fallback (used minus gained) can go negative and drift by
    floating-point epsilons, which breaks TOTAL_INCREASING accounting.
    Clamp to zero and round to three decimals in both paths.
    """
    direct_value = _as_float(direct)
    if direct_value is not None:
        return round(max(direct_value, 0.0), 3)
    derived_value = _as_float(derived)
    if derived_value is not None:
        return round(max(derived_value, 0.0), 3)
    return 0.0


class DataValidator:
    """Minimal validator that performs basic sanity checks on data."""

    def __init__(self):
        """Initialize the validator."""
        _LOGGER.info("Data validator initialized - minimal validation enabled")

    def is_valid_response(
        self,
        data: Dict[str, Any],
        timestamp: Optional[float] = None,
        last_soc: Optional[float] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Validate a realtime payload; see is_plausible_realtime."""
        return is_plausible_realtime(data, last_soc=last_soc)


# For backwards compatibility
BalancedAdvancedValidator = DataValidator
NeuralPhysicsValidator = DataValidator
EnergyDataValidator = DataValidator
