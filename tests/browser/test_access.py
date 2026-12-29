import pytest

from tests.browser.conftest import OpenPage
from tests.browser.history import synthetic

DATA = synthetic()


def item(name: str, project: str = "") -> str:
    (found,) = (
        f"#{kind}-{item.key}"
        for kind, items in (("test", DATA.tests), ("job", DATA.jobs))
        for item in items
        if (item.subject.name, item.subject.project) == (name, project)
    )
    return found


# One mark, with the class of each status in turn.
LOOKS = """mark => [..."pfrs"].map(letter => {
  mark.className = letter;
  return getComputedStyle(mark).backgroundColor;
})"""


@pytest.mark.parametrize(
    ("address", "grid"),
    [
        ("#overview", ".strip i.p"),
        ("#overview", ".legend i.p"),
        (item("uploads"), "#results a.p"),
        (item("uploads"), "#seconds i.p"),
        ("#patterns", "#map tbody .p"),
    ],
)
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_each_status_looks_different(
    open_page: OpenPage, address: str, grid: str, theme: str
) -> None:
    page = open_page(address)
    page.emulate_media(color_scheme="dark" if theme == "dark" else "light")
    looks = page.locator(grid).first.evaluate(LOOKS)
    assert len(set(looks)) == 4, looks
