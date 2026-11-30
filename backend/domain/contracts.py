"""Typed gauge stock, reference rods and paired readings."""
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

Key = Annotated[str, Field(min_length=2, max_length=50, pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]+$")]
Tick = Annotated[float, Field(ge=0, le=99000, multiple_of=.001)]


class GaugeState(StrEnum):
    STAGED = "staged"
    ACTIVE = "active"
    RETIRED = "retired"


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class StripInput(Input):
    code: Key
    tower: Key
    maker_ref: Key


class CheckpointInput(Input):
    tick: Tick
    certified_mm: float = Field(ge=0, le=90000, multiple_of=.001)
    reference: Key


class CorrectionInput(Input):
    tick: Tick
    corrected_mm: float = Field(ge=0, le=90000, multiple_of=.001)
    reference: Key


class ExchangeInput(Input):
    previous_gauge: Key | None = None
    calibration_job: int = Field(gt=0)
    seal_ref: Key


class VisitInput(Input):
    code: Key
    slate_ref: Key
    observed_gauge: Key


class ReadingInput(Input):
    slip_ref: Key
    observed_gauge: Key
    tick: Tick
