import re

from playwright.sync_api import Page, expect

from tests.browser.conftest import OpenPage
from tests.browser.history import empty, healthy, synthetic

DATA = synthetic()


def names(page: Page) -> list[str]:
    return page.locator("#map tbody th").all_inner_texts()


def test_opens_on_the_workflow_with_the_most_failures(open_page: OpenPage) -> None:
    page = open_page()
    page.get_by_role("link", name="Patterns").click()
    first = DATA.job_patterns[0]
    expect(page.get_by_role("heading", level=1)).to_have_text(first.headline)
    expect(page.locator("main")).to_contain_text(first.advice)
    expect(page.get_by_role("link", name="Patterns")).to_have_attribute("aria-current", "page")
    expect(page.get_by_label("Pipeline")).to_have_value(f"{first.repository} · {first.workflow}")


def test_another_workflow_and_another_kind(open_page: OpenPage) -> None:
    page = open_page("#patterns")
    page.get_by_label("Pipeline").select_option("me/shop · Nightly")
    expect(page.get_by_role("heading", level=1)).to_have_text("1 try broke many jobs at once")
    page.get_by_role("button", name="Tests", exact=True).click()
    first = DATA.test_patterns[0]
    expect(page.get_by_role("heading", level=1)).to_have_text(first.headline)
    expect(page.locator("main")).to_contain_text(first.advice)


def test_failures_of_each_try(open_page: OpenPage) -> None:
    page = open_page("#patterns")
    page.get_by_label("Pipeline").select_option("me/shop · Nightly")
    tries = page.locator("#map thead td")
    assert tries.locator(".c").all_inner_texts() == ["3", "", ""]
    # Not by the color alone.
    expect(tries.first).to_have_class("many")
    expect(tries.first.locator(".hidden")).to_have_text("15 Oct, try 1: 3 failed, many together")
    expect(page.locator("#map td.many")).to_have_count(4)
    expect(tries.nth(1)).not_to_have_class("many")


def test_what_failed_comes_first(open_page: OpenPage) -> None:
    page = open_page("#patterns")
    page.get_by_label("Pipeline").select_option("me/shop · CI")
    assert names(page) == ["deploy", "notify", "publish", "ui chrome", "unit"]
    expect(page.locator("#map thead td")).to_have_count(40)
    page.locator("#map tbody tr").first.get_by_role("link", name="18 Nov, try 2: failed").click()
    expect(page).to_have_url(re.compile("#run-44$"))


def test_long_map_grows(open_page: OpenPage) -> None:
    page = open_page("#patterns")
    page.get_by_role("button", name="Tests", exact=True).click()
    page.get_by_label("Pipeline").select_option("me/shop · CI")
    assert len(names(page)) == 30
    assert names(page)[:2] == ["legacy", "Checkout > pays [firefox]"]
    page.get_by_role("button", name="Show 37 more").click()
    assert len(names(page)) == 67
    expect(page.locator("#map tbody th a").nth(30)).to_be_focused()


def test_opens_at_the_newest_try(open_page: OpenPage) -> None:
    page = open_page()
    page.set_viewport_size({"width": 360, "height": 800})
    page.get_by_role("link", name="Patterns").click()
    page.get_by_label("Pipeline").select_option("me/shop · CI")
    box = page.get_by_role("region", name="Results by try")
    left = "box => [Math.round(box.scrollLeft), box.scrollWidth - box.clientWidth]"
    place, end = box.evaluate(left)
    assert place == end > 100
    box.focus()
    page.keyboard.press("ArrowLeft")
    page.wait_for_function("end => document.activeElement.scrollLeft < end", arg=end)


def test_no_failure_still_has_a_map(open_page: OpenPage) -> None:
    page = open_page("#patterns", healthy())
    expect(page.get_by_role("heading", level=1)).to_have_text("No failure lately")
    assert names(page) == ["unit"]
    page.get_by_role("button", name="Tests", exact=True).click()
    expect(page.get_by_role("heading", level=1)).to_have_text("No test report yet")


def test_no_run(open_page: OpenPage) -> None:
    page = open_page("#patterns", empty())
    expect(page.get_by_role("heading", level=1)).to_have_text("No run collected yet")
