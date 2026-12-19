import pytest
from unittest.mock import AsyncMock, MagicMock
from backend.telemetry_engine import TelemetryEngine


class MockBroadcast:
    def __init__(self):
        self.messages = []

    async def __call__(self, msg):
        self.messages.append(msg)


class MockLog:
    def __init__(self):
        self.events = []

    def __call__(self, event_type, payload):
        self.events.append((event_type, payload))


def make_engine(config=None):
    broadcast = MockBroadcast()
    log = MockLog()
    cfg = config or {
        'thresholds': {
            'early_threshold_sec': -90,
            'hard_brake_mps2': -2.8,
            'hard_accel_mps2': 2.5,
            'high_lateral_g': 0.35,
        },
        'app_lang': 'hu',
        'layover_sec': 600,
    }
    engine = TelemetryEngine(config=cfg, on_broadcast=broadcast, on_log=log)
    return engine, broadcast, log


@pytest.mark.asyncio
async def test_tier2_fires_once_per_trip():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 300.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is True
    assert engine._delay_gate_tier2_armed is False
    assert engine._delay_gate_last_fired_trip == engine.trip_id
    tier2_fired_count = sum(1 for e, p in log.events if e == 'delay_tier2_fired')
    assert tier2_fired_count == 1
    for _ in range(5):
        await engine.handle_packet({**tel, 'delay_sec': 350.0}, ('127.0.0.1', 9876))
    tier2_fired_count = sum(1 for e, p in log.events if e == 'delay_tier2_fired')
    assert tier2_fired_count == 1


@pytest.mark.asyncio
async def test_tier2_no_rearm_on_recovery():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 300.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is True
    assert engine._delay_gate_tier2_armed is False
    tel_recovery = {**tel, 'delay_sec': 30.0}
    await engine.handle_packet(tel_recovery, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is True
    assert engine._delay_gate_tier2_armed is False
    await engine.handle_packet({**tel, 'delay_sec': 400.0}, ('127.0.0.1', 9876))
    tier2_fired_count = sum(1 for e, p in log.events if e == 'delay_tier2_fired')
    assert tier2_fired_count == 1


@pytest.mark.asyncio
async def test_tier2_resets_on_new_trip():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 300.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is True
    engine.reset_trip('200E', 'Mercedes Citaro', reason='route_change')
    assert engine._delay_gate_tier2_armed is True
    assert engine._delay_gate_tier2_fired is False
    assert engine._delay_gate_last_fired_trip is None
    tel2 = {**tel, 'delay_sec': 300.0, 'route': '200E', 'bus_type': 'Mercedes Citaro'}
    await engine.handle_packet(tel2, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is True
    tier2_fired_count = sum(1 for e, p in log.events if e == 'delay_tier2_fired')
    assert tier2_fired_count == 2


@pytest.mark.asyncio
async def test_tier1_activates_at_180s():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 180.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier1_active is True
    tier1_events = [e for e, p in log.events if e == 'delay_tier1_activated']
    assert len(tier1_events) == 1


@pytest.mark.asyncio
async def test_tier1_clears_on_recovery():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 200.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier1_active is True
    tel_rec = {**tel, 'delay_sec': 100.0}
    await engine.handle_packet(tel_rec, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier1_active is False
    tier1_cleared = [e for e, p in log.events if e == 'delay_tier1_cleared']
    assert len(tier1_cleared) == 1


@pytest.mark.asyncio
async def test_tier3_recovery_clears_tier1_not_tier2():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 300.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier1_active is True
    assert engine._delay_gate_tier2_fired is True
    tel_rec = {**tel, 'delay_sec': 30.0}
    await engine.handle_packet(tel_rec, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier1_active is False
    assert engine._delay_gate_tier2_fired is True
    assert engine._delay_gate_tier2_armed is False
    tier3_events = [e for e, p in log.events if e == 'delay_tier3_recovery']
    assert len(tier3_events) == 1


@pytest.mark.asyncio
async def test_tier2_condition_remaining_runtime():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 720.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is True


@pytest.mark.asyncio
async def test_tier2_not_fire_below_threshold():
    engine, broadcast, log = make_engine()
    engine.reset_trip('100E', 'Volvo 7900', reason='test')
    tel = {
        'delay_sec': 500.0,
        'scheduled_runtime_sec': 3600.0,
        'tour_completion_pct': 50.0,
        'route': '100E',
        'bus_type': 'Volvo 7900',
        'in_game_time': '12:00:00',
        'current_stop': 'Stop A',
        'next_stops': ['Stop B', 'Stop C'],
    }
    await engine.handle_packet(tel, ('127.0.0.1', 9876))
    assert engine._delay_gate_tier2_fired is False
    assert engine._delay_gate_tier2_armed is True
