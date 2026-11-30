"""Execute a queued monotone scale-calibration job."""
from core.errors import DomainError
from domain.calibration_jobs import run_model


def run(conn, kind, payload, job_id=None):
    if kind != "calibrate_level_scale":
        raise DomainError(422, "Unknown reservoir scale job")
    return run_model(conn, payload["gauge"])
