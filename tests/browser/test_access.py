from typing import Literal

import pytest
from axe_playwright_python.sync_playwright import Axe
from playwright.sync_api import Page, expect

from tests.browser.conftest import OpenPage
from tests.browser.history import HOSTILE, empty, synthetic

Theme = Literal["light", "dark"]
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
    open_page: OpenPage, address: str, grid: str, theme: Theme
) -> None:
    page = open_page(address)
    page.emulate_media(color_scheme=theme)
    looks = page.locator(grid).first.evaluate(LOOKS)
    assert len(set(looks)) == 4, looks


SCREENS = {
    "home": "#overview",
    "test": item("pays", "firefox"),
    "long name": item(HOSTILE),
    "job": item("ui chrome"),
    "run": "#run-44",
    "patterns": "#patterns",
    "lost": "#nothing",
}
screens = pytest.mark.parametrize("address", SCREENS.values(), ids=SCREENS)


def problems(page: Page) -> list[str]:
    found = Axe().run(page).response["violations"]
    return [
        f"{rule['id']} ({rule['impact']}): {node['html'][:120]}"
        for rule in found
        for node in rule["nodes"][:3]
        if rule["impact"] in ("serious", "critical")
    ]


@screens
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_axe_finds_no_serious_problem(open_page: OpenPage, address: str, theme: Theme) -> None:
    page = open_page(address)
    page.emulate_media(color_scheme=theme)
    assert problems(page) == []


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_axe_with_everything_open(open_page: OpenPage, theme: Theme) -> None:
    page = open_page()
    page.emulate_media(color_scheme=theme)
    page.get_by_role("button", name="Tests", exact=True).click()
    page.get_by_text("More filters").click()
    page.get_by_label("Period").select_option("30")
    page.get_by_label("Pipeline").select_option("me/shop · CI")
    assert problems(page) == []
    page.get_by_label("Search tests").fill("zzz")
    assert problems(page) == []
    assert problems(open_page(dashboard=empty())) == []


@screens
def test_fits_a_phone(open_page: OpenPage, address: str) -> None:
    page = open_page()
    page.set_viewport_size({"width": 360, "height": 800})
    open_page(address)
    if summary := page.get_by_text("More filters").all():
        summary[0].click()
    wide = page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    assert wide[0] <= wide[1]
    outside = """marks => marks.filter(mark => {
      const box = mark.getBoundingClientRect();
      return box.width && !mark.closest(".scroll, .hidden") && (box.left < 0 || box.right > 360);
    }).map(mark => mark.outerHTML.slice(0, 100))"""
    assert page.locator("main *").evaluate_all(outside) == []


@screens
def test_controls_are_large_enough(open_page: OpenPage, address: str) -> None:
    page = open_page(address)
    page.set_viewport_size({"width": 360, "height": 800})
    if summary := page.get_by_text("More filters").all():
        summary[0].click()
    small = """marks => marks.filter(mark => mark.getBoundingClientRect().height < 44)
      .map(mark => mark.outerHTML.slice(0, 100))"""
    controls = page.locator("button, select, input, summary, nav a, .btn, .back, .logo")
    assert controls.evaluate_all(small) == []


def focus_outline(page: Page) -> tuple[str, float]:
    style, width = page.evaluate(
        "(({outlineStyle, outlineWidth}) => [outlineStyle, parseFloat(outlineWidth)])"
        "(getComputedStyle(document.activeElement))"
    )
    return style, width


def tab_to(page: Page, text: str) -> None:
    """Press Tab until the element with this text has the focus, which is always seen."""
    for _ in range(60):
        page.keyboard.press("Tab")
        style, width = focus_outline(page)
        assert style != "none", page.evaluate("document.activeElement.outerHTML")
        assert width >= 2
        if text in page.evaluate("document.activeElement.textContent"):
            return
    raise AssertionError(f"{text} was not reached")


def test_keyboard_goes_from_home_to_github(open_page: OpenPage) -> None:
    page = open_page()
    tab_to(page, "deploy")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", level=1)).to_have_text("deploy")
    tab_to(page, "Run of 18 Nov")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", level=1)).to_contain_text("Passed on try 3")
    tab_to(page, "Open on GitHub")


def test_reduced_motion(open_page: OpenPage) -> None:
    page = open_page()
    moving = "getComputedStyle(document.querySelector('.pick')).transitionDuration"
    assert page.evaluate(moving) != "0s"
    page.emulate_media(reduced_motion="reduce")
    assert page.evaluate(moving) == "0s"


def test_forced_colors_still_tell_a_failure(open_page: OpenPage) -> None:
    page = open_page()
    page.emulate_media(forced_colors="active")
    marks = page.locator("#start .pick").nth(1).locator(".strip i.f")
    expect(marks.first).to_have_text("×")
    look = "mark => [getComputedStyle(mark).borderTopStyle, mark.getBoundingClientRect().height]"
    passed = page.locator("#start .pick").nth(1).locator(".strip i.p").first
    # The system removes the backgrounds: a border keeps each mark visible.
    assert (passed.evaluate(look)[0], marks.first.evaluate(look)[0]) == ("solid", "solid")
    assert marks.first.evaluate(look)[1] > passed.evaluate(look)[1]
