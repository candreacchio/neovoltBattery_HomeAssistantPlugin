"""Tests for low-level neovolt_client helpers and the encryption fail-loud contract."""
from __future__ import annotations

import pytest

# neovolt_auth needs pycryptodome at module load; neovolt_client also imports it.
pytest.importorskip("Crypto.Cipher")
pytest.importorskip("aiohttp")


try:
    from custom_components.bytewatt.api import neovolt_auth, neovolt_client
    from custom_components.bytewatt.validation import (
        daily_discharge_value,
        is_plausible_realtime,
    )
except ModuleNotFoundError as exc:
    pytest.skip(f"Module not installed in this environment: {exc.name}", allow_module_level=True)

EncryptionError = neovolt_auth.EncryptionError
encrypt_password = neovolt_auth.encrypt_password
ByteWattAPIError = neovolt_client.ByteWattAPIError
_stat_value = neovolt_client._stat_value
_decode_json_object = neovolt_client._decode_json_object


def test_stat_value_returns_value_when_present():
    assert _stat_value({"epvtoday": 12.5}, "epvtoday") == 12.5
    assert _stat_value({"epvtoday": 0}, "epvtoday") == 0


def test_stat_value_coalesces_missing_key_to_zero():
    assert _stat_value({}, "epvtoday") == 0


def test_stat_value_coalesces_explicit_none_to_zero():
    """The fragile arithmetic path used to crash on None — never again."""
    assert _stat_value({"epvtoday": None}, "epvtoday") == 0


def test_battery_discharged_today_calculation_survives_partial_data():
    """The discharge calc used to raise TypeError when any input was None.
    With _stat_value, the calc must complete with sensible zeros."""
    stats_data = {
        "epvtoday": 10,
        "ehomeload": None,   # Missing field
        # efeedIn missing entirely
        "einput": 5,
        "echarge": 2,
    }
    pv_today    = _stat_value(stats_data, "epvtoday")
    consumed    = _stat_value(stats_data, "ehomeload")
    feed_in     = _stat_value(stats_data, "efeedIn")
    grid_import = _stat_value(stats_data, "einput")
    charged     = _stat_value(stats_data, "echarge")
    # Should not raise; the derived fallback is clamped at zero (issue #39).
    total_gained = pv_today + grid_import
    total_used   = consumed + feed_in + charged
    discharged = daily_discharge_value(None, total_used - total_gained)
    assert discharged == 0.0  # 0+0+2 - (10+5) = -13, clamped


def test_plausible_realtime_accepts_normal_payload():
    ok, reason = is_plausible_realtime(
        {"soc": 50.0, "pbat": -100.0, "ppv": 500.0, "pload": 600.0, "pgrid": 0.0},
        last_soc=49.0,
    )
    assert ok and reason is None


def test_plausible_realtime_rejects_transient_zero_jump():
    ok, reason = is_plausible_realtime(
        {"soc": 0.0, "pbat": 0.0, "ppv": 0.0, "pload": 0.0, "pgrid": 0.0},
        last_soc=100.0,
    )
    assert not ok
    assert "SOC jump" in reason


def test_plausible_realtime_rejects_invalid_soc():
    assert not is_plausible_realtime({"soc": "unavailable"})[0]
    assert not is_plausible_realtime({"soc": 101.0})[0]
    assert not is_plausible_realtime({})[0]
    assert not is_plausible_realtime({"soc": None})[0]


def test_plausible_realtime_allows_zero_without_previous_soc():
    ok, _reason = is_plausible_realtime(
        {"soc": 0.0, "pbat": 0.0, "ppv": 0.0, "pload": 0.0, "pgrid": 0.0}
    )
    assert ok


def test_daily_discharge_value_prefers_direct_and_clamps():
    assert daily_discharge_value(5.9, -13.0) == 5.9
    assert daily_discharge_value(None, -13.0) == 0.0
    assert daily_discharge_value("bad", 2.5) == 2.5
    assert daily_discharge_value(None, None) == 0.0
    assert daily_discharge_value(-1.5, 3.0) == 0.0


def test_encryption_known_vector():
    """Anchor a known cipher output so we'd catch any regression in the
    encryption algorithm (key derivation, IV, padding, base64)."""
    assert encrypt_password("1", "caraa") == "CH1iL1FqYK9bhTd9izZyMA=="
    assert encrypt_password("1", "carraa") == "oFzzKemj3O4WP92FBSjZzw=="


def test_encryption_error_is_runtime_error_subclass():
    """Callers can catch RuntimeError generically and still get EncryptionError."""
    assert issubclass(EncryptionError, RuntimeError)


def test_bytewatt_api_error_is_exception_subclass():
    """The coordinator catches Exception broadly — ByteWattAPIError must match."""
    assert issubclass(ByteWattAPIError, Exception)


# ---------------------------------------------------------------------------
# _decode_json_object — must reject non-object JSON before .get() crashes
# ---------------------------------------------------------------------------

class _FakeResponse:
    """Minimal stand-in for aiohttp.ClientResponse."""

    def __init__(self, json_value=None, raise_exc=None):
        self._json_value = json_value
        self._raise_exc = raise_exc

    async def json(self):
        if self._raise_exc is not None:
            raise self._raise_exc
        return self._json_value


@pytest.mark.asyncio
async def test_decode_returns_dict_for_object():
    result = await _decode_json_object(_FakeResponse({"code": 200}), "ctx")
    assert result == {"code": 200}


@pytest.mark.asyncio
async def test_decode_returns_none_for_array():
    """Body is valid JSON but a list — `.get('code')` would crash later."""
    result = await _decode_json_object(_FakeResponse(["error", "details"]), "ctx")
    assert result is None


@pytest.mark.asyncio
async def test_decode_returns_none_for_string():
    """Body is valid JSON but a bare string."""
    result = await _decode_json_object(_FakeResponse("just an error message"), "ctx")
    assert result is None


@pytest.mark.asyncio
async def test_decode_returns_none_for_null():
    result = await _decode_json_object(_FakeResponse(None), "ctx")
    assert result is None


@pytest.mark.asyncio
async def test_decode_returns_none_on_value_error():
    """ValueError covers json.JSONDecodeError for malformed bodies."""
    result = await _decode_json_object(_FakeResponse(raise_exc=ValueError("bad json")), "ctx")
    assert result is None
