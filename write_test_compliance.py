import pytest
import time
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


class TestDispatchCompliance:
    @pytest.fixture
    def engine(self):
        return make_engine()[0]

    @pytest.mark.asyncio
    async def test_veszleallas_compliance_missed_after_20s(self, engine):
        engine.active_warning = {
            'status_tag': 'VESZLEALLAS',
            'severity': 'CRITICAL',
            'directive_title': 'Azonnali biztonsagi megallas',
            'cancels_route': True,
        }
        tel = {'speed_kmh': 30.0, 'delay_sec': 100.0}
        engine._dispatch_compliance['veszleallas_started_at'] = time.time() - 25.0
        engine._dispatch_compliance['veszleallas_counted'] = False
        await engine._check_dispatch_compliance(tel, 30.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 1
        assert engine.active_warning.get('compliance_status') == 'MISSED'
        assert engine._dispatch_compliance['veszleallas_counted'] is True

    @pytest.mark.asyncio
    async def test_veszleallas_compliance_met_when_stopped(self, engine):
        engine.active_warning = {
            'status_tag': 'VESZLEALLAS',
            'severity': 'CRITICAL',
            'directive_title': 'Azonnali biztonsagi megallas',
            'cancels_route': True,
        }
        tel = {'speed_kmh': 2.0, 'delay_sec': 100.0}
        engine._dispatch_compliance['veszleallas_started_at'] = time.time() - 10.0
        await engine._check_dispatch_compliance(tel, 2.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 0
        assert engine.active_warning.get('compliance_status') == 'COMPLIED'
        assert engine._dispatch_compliance['complied'] is True

    @pytest.mark.asyncio
    async def test_veszleallas_no_double_count(self, engine):
        engine.active_warning = {
            'status_tag': 'VESZLEALLAS',
            'severity': 'CRITICAL',
            'directive_title': 'Azonnali biztonsagi megallas',
            'cancels_route': True,
        }
        tel = {'speed_kmh': 30.0, 'delay_sec': 100.0}
        engine._dispatch_compliance['veszleallas_started_at'] = time.time() - 25.0
        engine._dispatch_compliance['veszleallas_counted'] = True
        await engine._check_dispatch_compliance(tel, 30.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 0

    @pytest.mark.asyncio
    async def test_rovidites_compliance_missed_unacknowledged(self, engine):
        engine.active_warning = {
            'status_tag': 'ROVIDITES',
            'target_stop': 'Kelenfold vasutallomas',
            'severity': 'HIGH',
            'directive_title': 'Csonkamenet a Kelenfold vasutallomas',
            'cancels_route': True,
        }
        tel = {'current_stop': 'Kelenfold vasutallomas', 'speed_kmh': 0.0}
        engine._dispatch_compliance['action_acknowledged'] = False
        engine._dispatch_compliance['was_at_target_stop'] = True
        await engine._check_dispatch_compliance(tel, 0.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 1
        assert engine.active_warning.get('compliance_status') == 'MISSED'
        assert engine._dispatch_compliance['rovidites_counted'] is True

    @pytest.mark.asyncio
    async def test_rovidites_compliance_met_when_acknowledged(self, engine):
        engine.active_warning = {
            'status_tag': 'ROVIDITES',
            'target_stop': 'Kelenfold vasutallomas',
            'severity': 'HIGH',
            'directive_title': 'Csonkamenet a Kelenfold vasutallomas',
            'cancels_route': True,
            'action_acknowledged': True,
        }
        tel = {'current_stop': 'Kelenfold vasutallomas', 'speed_kmh': 0.0}
        engine._dispatch_compliance['action_acknowledged'] = True
        engine._dispatch_compliance['was_at_target_stop'] = True
        await engine._check_dispatch_compliance(tel, 0.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 0
        assert engine.active_warning.get('compliance_status') == 'COMPLIED'

    @pytest.mark.asyncio
    async def test_rovidites_compliance_missed_passed_stop(self, engine):
        engine.active_warning = {
            'status_tag': 'ROVIDITES',
            'target_stop': 'Kelenfold vasutallomas',
            'severity': 'HIGH',
            'directive_title': 'Csonkamenet a Kelenfold vasutallomas',
            'cancels_route': True,
        }
        engine._dispatch_compliance['was_at_target_stop'] = True
        tel = {'current_stop': 'Moricz Zsigmond korter', 'speed_kmh': 30.0}
        await engine._check_dispatch_compliance(tel, 30.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 1
        assert engine.active_warning.get('compliance_status') == 'MISSED'
        assert engine._dispatch_compliance['rovidites_counted'] is True

    @pytest.mark.asyncio
    async def test_rovidites_no_double_count(self, engine):
        engine.active_warning = {
            'status_tag': 'ROVIDITES',
            'target_stop': 'Kelenfold vasutallomas',
            'severity': 'HIGH',
            'directive_title': 'Csonkamenet a Kelenfold vasutallomas',
            'cancels_route': True,
        }
        engine._dispatch_compliance['was_at_target_stop'] = True
        engine._dispatch_compliance['rovidites_counted'] = True
        tel = {'current_stop': 'Moricz Zsigmond korter', 'speed_kmh': 30.0}
        await engine._check_dispatch_compliance(tel, 30.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 0

    @pytest.mark.asyncio
    async def test_rovidites_compliance_met_on_trip_end_acknowledged(self, engine):
        engine.active_warning = {
            'status_tag': 'ROVIDITES',
            'target_stop': 'Kelenfold vasutallomas',
            'severity': 'HIGH',
            'directive_title': 'Csonkamenet a Kelenfold vasutallomas',
            'cancels_route': True,
            'action_acknowledged': True,
        }
        engine.trip_ended = True
        engine._dispatch_compliance['action_acknowledged'] = True
        tel = {'current_stop': 'Some Stop', 'speed_kmh': 0.0}
        await engine._check_dispatch_compliance(tel, 0.0, engine.active_warning)
        assert engine._metric_dispatch_miss == 0
        assert engine.active_warning.get('compliance_status') == 'COMPLIED'
