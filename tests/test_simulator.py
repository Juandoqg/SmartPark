import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import simulator
from simulator import (
    ActiveSession,
    SimUser,
    Summary,
    choose_event,
    entry_candidates,
    overdue_sessions,
    pick_session_to_exit,
    schedule_offsets,
    tariff_for,
)

NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)


def session(session_id, minutes_ago):
    return ActiveSession(session_id, "tok", f"veh-{session_id}", NOW - timedelta(minutes=minutes_ago))


def test_same_seed_gives_same_event_sequence():
    kinds = ("entry", "exit", "reservation", "payment")
    rng_a, rng_b = random.Random(42), random.Random(42)
    sequence_a = [choose_event(rng_a, set(kinds)) for _ in range(50)]
    sequence_b = [choose_event(rng_b, set(kinds)) for _ in range(50)]
    assert sequence_a == sequence_b
    assert set(sequence_a) <= set(kinds)


def test_choose_event_only_picks_possible_kinds_and_none_when_empty():
    rng = random.Random(1)
    picks = {choose_event(rng, {"exit", "payment"}) for _ in range(200)}
    assert picks == {"exit", "payment"}
    assert choose_event(rng, set()) is None
    assert choose_event(rng, {"unknown"}) is None


def test_overdue_session_forces_exit_before_anything_else():
    rng = random.Random(3)
    picks = {choose_event(rng, {"entry", "exit", "payment"}, overdue=True) for _ in range(50)}
    assert picks == {"exit"}


def test_schedule_offsets_match_rate_and_duration():
    assert schedule_offsets(2.0, 30) == [i * 0.5 for i in range(60)]
    assert len(schedule_offsets(0.3, 10)) == 3
    assert schedule_offsets(0, 10) == []
    assert schedule_offsets(2.0, 0) == []


def test_exit_respects_max_stay_by_picking_overdue_sessions_first():
    active = [session("fresh", 5), session("old", 150), session("older", 300)]
    assert [s.session_id for s in overdue_sessions(active, NOW, 120)] == ["old", "older"]
    rng = random.Random(0)
    picks = {pick_session_to_exit(rng, active, NOW, 120).session_id for _ in range(50)}
    assert picks <= {"old", "older"}


def test_exit_picks_any_active_session_when_none_is_overdue():
    active = [session("a", 5), session("b", 10)]
    rng = random.Random(0)
    picks = {pick_session_to_exit(rng, active, NOW, 120).session_id for _ in range(100)}
    assert picks == {"a", "b"}


def test_entry_candidates_skip_busy_vehicles_and_incompatible_spaces():
    moto = {"id": "moto-1", "vehicle_type": "moto"}
    car = {"id": "car-1", "vehicle_type": "carro"}
    busy_car = {"id": "car-2", "vehicle_type": "carro"}
    user = SimUser("u1", "tok", [moto, car, busy_car])
    spaces = [
        {"id": "s-car", "allowed_vehicle_types": ["carro"]},
        {"id": "s-any", "allowed_vehicle_types": ["carro", "moto"]},
    ]
    pairs = entry_candidates([user], spaces, busy_vehicle_ids={"car-2"})
    assert [(v["id"], s["id"]) for _, v, s in pairs] == [
        ("moto-1", "s-any"),
        ("car-1", "s-car"),
        ("car-1", "s-any"),
    ]


def test_tariff_for_matches_vehicle_type():
    tariffs = [{"id": "t1", "vehicle_type": "carro"}, {"id": "t2", "vehicle_type": "moto"}]
    assert tariff_for(tariffs, "moto") == {"id": "t2", "vehicle_type": "moto"}
    assert tariff_for(tariffs, "bicicleta") is None


def test_summary_counts_events_and_errors_by_status():
    summary = Summary()
    summary.ok("entry")
    summary.ok("entry")
    summary.ok("exit")
    summary.skip()
    summary.error(409)
    summary.error(409)
    summary.error("network")
    assert summary.line() == (
        "entry=2 exit=1 reservation=0 payment=0 skipped=1 errors=3 (409=2, network=1)"
    )


def test_summary_without_errors_says_none():
    assert Summary().line().endswith("errors=0 (none)")


def test_settle_records_success_only_for_expected_status():
    class Response:
        def __init__(self, status_code):
            self.status_code = status_code

    summary = Summary()
    assert simulator.settle(summary, "payment", Response(201), ok=(201,)) is not None
    assert simulator.settle(summary, "payment", Response(409), ok=(201,)) is None
    assert simulator.settle(summary, "payment", None, ok=(201,)) is None
    assert summary.counts["payment"] == 1
    assert summary.errors == {"409": 1, "network": 1}


def test_parse_time_treats_naive_values_as_utc():
    assert simulator.parse_time("2026-12-14T12:00:00") == NOW.replace(tzinfo=timezone.utc)
    assert simulator.parse_time("2026-12-14T12:00:00+00:00").utcoffset() == timedelta(0)
