from random import Random

from hypothesis import given
from hypothesis import strategies as st

from flakiness.analyzer import summarize
from flakiness.models import Execution, Status
from tests.paths import REAL, SYNTHETIC, executions_of

names = st.text("ab", max_size=2)
executions = st.builds(
    Execution,
    suite=names,
    class_name=names,
    name=names,
    status=st.sampled_from(Status),
    duration=st.none() | st.floats(0, 100),
    message=st.none() | names,
    project=names,
    occurrence=st.integers(1, 3),
)


def test_summary_of_mixed() -> None:
    s = summarize(executions_of(SYNTHETIC / "mixed.xml"), slowest=2)
    assert (s.total, s.passed, s.failed, s.skipped) == (5, 2, 2, 1)
    assert [e.name for e in s.failures] == ["breaks", "fails"]
    assert [e.name for e in s.slowest] == ["long", "fails"]


def test_skipped_tests_are_not_ranked() -> None:
    s = summarize(executions_of(SYNTHETIC / "mixed.xml"))
    assert [e.name for e in s.slowest] == ["long", "fails", "passes", "breaks"]


def test_cases_without_duration_are_counted_and_not_ranked() -> None:
    s = summarize(executions_of(REAL / "pgtap.xml"))
    assert (s.total, s.without_duration, s.slowest) == (5, 5, ())


def test_skipped_without_duration_is_not_counted_as_missing() -> None:
    skipped = Execution("s", "c", "n", Status.SKIPPED, None, None)
    assert summarize([skipped]).without_duration == 0


@given(st.lists(executions), st.randoms())
def test_order_does_not_change_the_summary(items: list[Execution], random: Random) -> None:
    shuffled = items[:]
    random.shuffle(shuffled)
    assert summarize(items) == summarize(shuffled)
    assert summarize(items).total == len(items)
