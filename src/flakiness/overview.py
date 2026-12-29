"""Everything that a report shows, in one record. Pure functions."""

from collections.abc import Sequence
from dataclasses import dataclass

from flakiness.detector import Detection, detect
from flakiness.models import Result
from flakiness.speed import Speed, measure
from flakiness.trend import Trend, weekly


@dataclass(frozen=True, slots=True)
class History:
    """What was read, and what was left out."""

    runs: int
    ignored_jobs: int = 0
    imported_reports: int = 0


@dataclass(frozen=True, slots=True)
class Overview:
    tests: Detection
    jobs: Detection
    speed: Speed
    trend: Trend
    history: History


def overview(tests: Sequence[Result], jobs: Sequence[Result], history: History) -> Overview:
    return Overview(detect(tests), detect(jobs), measure(tests), weekly(tests, jobs), history)
