from pathlib import Path

from flakiness.models import Execution
from flakiness.parsers.junit import parse

FIXTURES = Path(__file__).parent / "fixtures"
REAL = FIXTURES / "real"
SYNTHETIC = FIXTURES / "synthetic"


def executions_of(path: Path) -> list[Execution]:
    return list(parse(path.read_bytes()).executions)
