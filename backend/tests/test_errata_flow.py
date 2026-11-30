"""End-to-end domain tests for the reference-rod errata state machine.

These run the real domain modules (real PCHIP math, real SQL strings) on the
in-memory harness from ``fakedb`` because no PostgreSQL server is available.
"""
import pytest

from core.errors import DomainError
from domain import calibration_jobs, double_reading, field_visits, gauge_exchange
from domain import level_handoffs, reference_rods, rod_errata, tasks
from domain.contracts import CheckpointInput, CorrectionInput, ExchangeInput
from domain.contracts import ReadingInput, StripInput, VisitInput
from tests.fakedb import FakeConn

RODS = ((0, 160), (100, 460), (200, 1020), (300, 1820), (400, 2570), (500, 3210))


class World:
    def __init__(self):
        self.conn = FakeConn()
        c = self.conn
        c.execute(
            "INSERT INTO users(id,username,password,role,active) VALUES (%s,%s,%s,%s,%s)",
            (1, "admin", "x", "admin", True),
        )
        c.execute(
            "INSERT INTO users(id,username,password,role,active) VALUES (%s,%s,%s,%s,%s)",
            (2, "operator", "x", "operator", True),
        )
        c.execute(
            "INSERT INTO water_towers(code,station,low_level_mm,high_level_mm) VALUES (%s,%s,%s,%s)",
            ("SHG-T01", "stone-tower", 250, 3000),
        )
        c.execute(
            "INSERT INTO gauge_strips(code,tower,maker_ref,status) VALUES (%s,%s,%s,%s)",
            ("SHG-A", "SHG-T01", "PLATE-A", "staged"),
        )
        for tick, height in RODS:
            reference_rods.add(c, "SHG-A", CheckpointInput(
                tick=tick, certified_mm=height, reference=f"ROD-A-{tick}"))

    def calibrate(self, code="SHG-A"):
        from psycopg.types.json import Jsonb
        job = calibration_jobs.submit(self.conn, code)
        result = tasks.run(self.conn, "calibrate_level_scale", {"gauge": code}, job["id"])
        self.conn.execute(
            "UPDATE jobs SET status='succeeded', result=%s, completed_at=now() WHERE id=%s",
            (Jsonb(result), job["id"]),
        )
        calibration_jobs.mark_verified(self.conn, job["id"])
        return job["id"], result

    def fail_calibration(self, code="SHG-A", monkeypatch=None):
        job = calibration_jobs.submit(self.conn, code)

        def boom(*_args, **_kwargs):
            raise DomainError(409, "Need five ordered rod heights")

        monkeypatch.setattr(tasks, "run_model", boom)
        with pytest.raises(DomainError):
            tasks.run(self.conn, "calibrate_level_scale", {"gauge": code}, job["id"])
        self.conn.execute(
            "UPDATE jobs SET status='failed', error=%s, completed_at=now() WHERE id=%s",
            ("Need five ordered rod heights", job["id"]),
        )
        monkeypatch.undo()
        return job["id"]

    def install(self, job_id):
        return gauge_exchange.install(
            self.conn, "SHG-A",
            ExchangeInput(previous_gauge=None, calibration_job=job_id, seal_ref="SEAL-1"),
            "admin",
        )

    def open_visit(self, code="SLATE-AM"):
        return field_visits.open_visit(
            self.conn, "SHG-T01",
            VisitInput(code=code, slate_ref=f"SLATE-{code}", observed_gauge="SHG-A"),
            "operator",
        )

    def read(self, visit, reader, tick, slip):
        return double_reading.add(
            self.conn, visit, ReadingInput(slip_ref=slip, observed_gauge="SHG-A", tick=tick),
            reader,
        )


@pytest.fixture
def world():
    return World()


def test_baseline_flow_then_immutable_signed_handoff(world):
    job_id, _ = world.calibrate()
    world.install(job_id)
    world.open_visit()
    first = world.read("SLATE-AM", "operator", 247.0, "SLIP-1")
    second = world.read("SLATE-AM", "admin", 247.5, "SLIP-2")
    assert first["interpolated_mm"] is not None
    assert abs(first["interpolated_mm"] - second["interpolated_mm"]) <= 8.0
    handoff = level_handoffs.issue(world.conn, "SLATE-AM", "admin")
    assert handoff["interpolated_mm"] > 0

    report = level_handoffs.review(world.conn, "SLATE-AM")
    assert report["matches_record"] is True
    assert report["handoff_calibration_job"] == job_id
    assert {c["handoff_calibration_job"] for c in report["original_curve_check"]} == {job_id}


def test_disagreement_blocks_handoff(world):
    job_id, _ = world.calibrate()
    world.install(job_id)
    world.open_visit()
    world.read("SLATE-AM", "operator", 247.0, "SLIP-1")
    world.read("SLATE-AM", "admin", 300.0, "SLIP-2")
    with pytest.raises(DomainError, match="differ by more than 8 mm"):
        level_handoffs.issue(world.conn, "SLATE-AM", "admin")


def test_errata_hold_lifecycle(world):
    job_id, _ = world.calibrate()
    world.install(job_id)
    world.open_visit()
    world.read("SLATE-AM", "operator", 247.0, "SLIP-1")
    world.read("SLATE-AM", "admin", 247.5, "SLIP-2")

    erratum = rod_errata.record(
        world.conn, "SHG-A", CorrectionInput(tick=200, corrected_mm=1030, reference="ROD-FIX-1"),
        "admin",
    )
    assert erratum["sequence"] == 1
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is True

    # No fresh curve yet: slips are still accepted, but cannot be converted.
    slip = world.read("SLATE-AM", "operator", 248.0, "SLIP-3")
    assert slip["calibration_job"] is None
    assert slip["interpolated_mm"] is None

    # Issue is frozen while the hold is open, even though two latest slips exist.
    with pytest.raises(DomainError, match="Errata hold"):
        level_handoffs.issue(world.conn, "SLATE-AM", "admin")

    # A stale job tied to the old rods cannot release the hold.
    assert calibration_jobs.mark_verified(world.conn, job_id)["hold_errata"] == 1

    new_job, result = world.calibrate()
    assert result["reference_sha256"] != _fingerprint_for(world, job_id)
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is False

    # Latest slips are recomputed against the new curve and re-checked.
    converted = world.read("SLATE-AM", "admin", 248.5, "SLIP-4")
    assert converted["calibration_job"] == new_job
    handoff = level_handoffs.issue(world.conn, "SLATE-AM", "admin")
    assert handoff is not None


def test_two_consecutive_errata_only_newest_verified_curve_releases(world, monkeypatch):
    first_job, _ = world.calibrate()
    world.install(first_job)

    rod_errata.record(world.conn, "SHG-A", CorrectionInput(
        tick=200, corrected_mm=1030, reference="ROD-FIX-1"), "admin")
    second_job, _ = world.calibrate()
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is False

    # Second correction before the slate is signed.
    rod_errata.record(world.conn, "SHG-A", CorrectionInput(
        tick=200, corrected_mm=1045, reference="ROD-FIX-2"), "admin")
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is True

    # The curve from the first correction now completes "late": out of order.
    assert calibration_jobs.mark_verified(world.conn, second_job)["hold_errata"] == 2

    # Failed recalibration can simply be retried.
    world.fail_calibration(monkeypatch=monkeypatch)
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is True
    third_job, _ = world.calibrate()
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is False

    world.open_visit()
    world.read("SLATE-AM", "operator", 247.0, "SLIP-1")
    world.read("SLATE-AM", "admin", 247.2, "SLIP-2")
    handoff = level_handoffs.issue(world.conn, "SLATE-AM", "admin")
    assert handoff is not None
    assert len(rod_errata.history(world.conn, "SHG-A")) == 2


def test_signed_handoff_keeps_original_curve_after_later_errata(world):
    job_id, original = world.calibrate()
    world.install(job_id)
    world.open_visit()
    world.read("SLATE-AM", "operator", 247.0, "SLIP-1")
    world.read("SLATE-AM", "admin", 247.5, "SLIP-2")
    handoff = level_handoffs.issue(world.conn, "SLATE-AM", "admin")
    original_value = float(handoff["interpolated_mm"])

    rod_errata.record(world.conn, "SHG-A", CorrectionInput(
        tick=200, corrected_mm=1030, reference="ROD-FIX-1"), "admin")
    world.calibrate()

    report = level_handoffs.review(world.conn, "SLATE-AM")
    assert report["recorded_interpolated_mm"] == original_value
    assert report["matches_record"] is True
    assert report["handoff_calibration_job"] == job_id
    assert level_handoffs.for_visit(world.conn, "SLATE-AM")["interpolated_mm"] == handoff["interpolated_mm"]


def test_slips_before_errata_review_against_handoff_curve(world):
    """Latest slips recorded on the old curve are re-issued on the new one;
    review must follow the curve pinned on the handoff, not each slip's pin."""
    old_job, _ = world.calibrate()
    world.install(old_job)
    world.open_visit()
    world.read("SLATE-AM", "operator", 247.0, "SLIP-1")
    world.read("SLATE-AM", "admin", 247.2, "SLIP-2")

    rod_errata.record(world.conn, "SHG-A", CorrectionInput(
        tick=200, corrected_mm=1030, reference="ROD-FIX-1"), "admin")
    new_job, _ = world.calibrate()
    assert rod_errata.is_on_hold(world.conn, "SHG-A") is False

    handoff = level_handoffs.issue(world.conn, "SLATE-AM", "admin")
    assert handoff["calibration_job"] == new_job
    report = level_handoffs.review(world.conn, "SLATE-AM")
    assert report["handoff_calibration_job"] == new_job
    assert report["matches_record"] is True
    assert {c["pinned_calibration_job"] for c in report["original_curve_check"]} == {old_job}


def test_errata_validation_rules(world):
    job_id, _ = world.calibrate()
    world.install(job_id)

    # A staged strip cannot be corrected.
    world.conn.execute(
        "INSERT INTO gauge_strips(code,tower,maker_ref,status) VALUES (%s,%s,%s,%s)",
        ("SHG-B", "SHG-T01", "PLATE-B", "staged"),
    )
    with pytest.raises(DomainError, match="only apply to the strip currently in service"):
        rod_errata.record(world.conn, "SHG-B", CorrectionInput(
            tick=200, corrected_mm=1030, reference="ROD-B"), "admin")

    with pytest.raises(DomainError, match="No rod checkpoint"):
        rod_errata.record(world.conn, "SHG-A", CorrectionInput(
            tick=333, corrected_mm=1030, reference="ROD-X"), "admin")

    with pytest.raises(DomainError, match="must differ"):
        rod_errata.record(world.conn, "SHG-A", CorrectionInput(
            tick=200, corrected_mm=1020, reference="ROD-X"), "admin")


def test_staged_checkpoints_remain_immutable(world):
    world.conn.execute(
        "INSERT INTO gauge_strips(code,tower,maker_ref,status) VALUES (%s,%s,%s,%s)",
        ("SHG-B", "SHG-T01", "PLATE-B", "staged"),
    )
    reference_rods.add(world.conn, "SHG-B", CheckpointInput(
        tick=10, certified_mm=100, reference="ROD-B-10"))
    job_id, _ = world.calibrate()
    world.install(job_id)
    with pytest.raises(DomainError, match="immutable"):
        reference_rods.add(world.conn, "SHG-A", CheckpointInput(
            tick=10, certified_mm=100, reference="ROD-A-NEW"))


def test_exchange_rejects_stale_calibration_after_errata(world):
    job_id, _ = world.calibrate()
    world.install(job_id)
    world.conn.execute(
        "INSERT INTO gauge_strips(code,tower,maker_ref,status) VALUES (%s,%s,%s,%s)",
        ("SHG-C", "SHG-T01", "PLATE-C", "staged"),
    )
    for tick, height in RODS:
        reference_rods.add(world.conn, "SHG-C", CheckpointInput(
            tick=tick, certified_mm=height + 5, reference=f"ROD-C-{tick}"))
    staged_job, _ = world.calibrate("SHG-C")
    # Tamper with the staged strip after its successful calibration.
    reference_rods.add(world.conn, "SHG-C", CheckpointInput(
        tick=10, certified_mm=200, reference="ROD-C-10"))  # different tick, still changes set
    with pytest.raises(DomainError, match="Reference data changed"):
        gauge_exchange.install(
            world.conn, "SHG-C",
            ExchangeInput(previous_gauge="SHG-A", calibration_job=staged_job, seal_ref="SEAL-2"),
            "admin",
        )


def _fingerprint_for(world, job_id):
    row = world.conn.execute("SELECT result FROM jobs WHERE id=%s", (job_id,)).fetchone()
    return row["result"]["reference_sha256"]
