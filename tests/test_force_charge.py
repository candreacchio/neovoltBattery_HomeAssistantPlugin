"""Tests for instant force charge (ForceChargeAPI + manager + power parsing)."""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

pytest.importorskip("homeassistant")

from custom_components.bytewatt.api.settings import ForceChargeAPI  # noqa: E402
from custom_components.bytewatt.inverters import apply_power_data  # noqa: E402
from custom_components.bytewatt.settings_manager import SettingsManager  # noqa: E402


class _FakeClient:
    """Minimal NeovoltClient stand-in recording GET/PUT calls."""

    def __init__(self) -> None:
        self.host_system_id = "host123"
        self.calls = []
        self.get_data = {}
        self.put_response = {"code": 200, "msg": "Success", "data": ["sn1"]}

    async def _async_get(self, endpoint):
        self.calls.append(("GET", endpoint, None))
        return {"code": 200, "msg": "Success", "data": self.get_data.get(endpoint)}

    async def _async_put(self, endpoint, payload):
        self.calls.append(("PUT", endpoint, payload))
        return dict(self.put_response)


def test_fetch_status_parses_bool() -> None:
    client = _FakeClient()
    client.get_data["api/iterate/sysSet/getForceChargeStatus?id=host123"] = True
    api = ForceChargeAPI(client)
    assert asyncio.run(api.fetch_status(max_retries=1)) is True


def test_fetch_limit_parses_number() -> None:
    client = _FakeClient()
    client.get_data["api/iterate/sysSet/getForceChargeLimit?id=host123"] = 100.0
    api = ForceChargeAPI(client)
    assert asyncio.run(api.fetch_limit(max_retries=1)) == 100.0


def test_stop_sends_id_only() -> None:
    client = _FakeClient()
    api = ForceChargeAPI(client)
    assert asyncio.run(api.stop(max_retries=1)) is True
    method, endpoint, payload = client.calls[-1]
    assert method == "PUT"
    assert endpoint.endswith("sysSet/stopCharge")
    assert payload == {"id": "host123"}


def test_start_payload_uses_bat_use_cap() -> None:
    payload = ForceChargeAPI._start_payload("host123", 100.0)
    assert payload == {"id": "host123", "batUseCap": 100}


def test_manager_set_force_charge_fetches_limit_and_caches() -> None:
    class _StubHass:
        pass

    client = _FakeClient()
    client.get_data["api/iterate/sysSet/getForceChargeLimit?id=host123"] = 80.0
    manager = SettingsManager(_StubHass(), client, "entry1")

    assert asyncio.run(manager.set_force_charge(True)) is True
    assert manager.force_charge_state is True
    put_calls = [c for c in client.calls if c[0] == "PUT"]
    assert put_calls[-1][2] == {"id": "host123", "batUseCap": 80}

    assert asyncio.run(manager.set_force_charge(False)) is True
    assert manager.force_charge_state is False


def test_apply_power_data_captures_force_charge_mode() -> None:
    inverters = {"sn1": {"power": None, "power_updated": None}}
    now = datetime(2026, 12, 13, tzinfo=timezone.utc)
    ok = apply_power_data(
        inverters, "sn1", {"soc": 50.0, "pbat": -100.0, "forceChargeMode": True}, now
    )
    assert ok is True
    assert inverters["sn1"]["force_charge_mode"] is True
