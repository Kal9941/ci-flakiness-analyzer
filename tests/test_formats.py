"""One excerpt of a real report per test tool."""

import pytest

from tests.paths import REAL, executions_of

CART = "Shopping cart › Should add an item and show it in the cart"
USERS = "Alternative Users & Known Defects Tests"
IMAGES = "Should show the wrong images and block the checkout for problem_user"
COMMAND_LOG = "io.github.kal9941.saucedemo.unit.CommandLogTest"
LANGUAGE = "com.kal9941.forca.AppLanguageTest"
CHANGELOG = (
    "every changelog version records its agent rules, and the newest one is the current version"
)


@pytest.mark.parametrize(
    ("tool", "first", "total", "timed"),
    [
        ("pytest", ("pytest", "", "tests.test_api", "test_answer_contract"), 5, True),
        (
            "playwright",
            ("tests/ui/cart.spec.ts", "chromium", "tests/ui/cart.spec.ts", CART),
            6,
            True,
        ),
        ("cypress", (USERS, "", IMAGES, f"{USERS} {IMAGES}"), 3, True),
        (
            "cucumber",
            (
                "Cucumber",
                "",
                "Accessibility",
                "Should have no serious or critical violation on the login page",
            ),
            3,
            True,
        ),
        (
            "surefire",
            (
                COMMAND_LOG,
                "",
                COMMAND_LOG,
                "Should render one line per command with its offset, target, duration and result",
            ),
            3,
            True,
        ),
        ("gradle", (LANGUAGE, "", LANGUAGE, "numbers"), 3, True),
        ("node", ("", "", "test", CHANGELOG), 3, True),
        (
            "pgtap",
            (
                "account_deletion.test.sql",
                "",
                "account_deletion.test.sql",
                "delete_my_account() exists",
            ),
            5,
            False,
        ),
    ],
)
def test_report_of_the_tool(
    tool: str, first: tuple[str, str, str, str], total: int, timed: bool
) -> None:
    got = executions_of(REAL / f"{tool}.xml")
    assert (got[0].suite, got[0].project, got[0].class_name, got[0].name) == first
    assert len(got) == total
    assert all((e.duration is not None) is timed for e in got)


def test_real_excerpts_have_no_data_of_the_machine() -> None:
    reports = {path.name: path.read_text(encoding="utf-8") for path in REAL.glob("*.xml")}
    assert len(reports) == 8
    for name, text in reports.items():
        for private in ("/home/runner", "runnervm", "<properties"):
            assert private not in text, name
