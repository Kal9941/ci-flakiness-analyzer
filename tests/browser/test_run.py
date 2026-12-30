import re

from playwright.sync_api import expect

from tests.browser.conftest import OpenPage


def test_passed_on_another_try(open_page: OpenPage) -> None:
    page = open_page("#run-44")
    expect(page.get_by_role("heading", level=1)).to_have_text("Passed on try 3, with the same code")
    expect(page.locator("main")).to_contain_text("18 Nov 2026, 09:00 UTC")
    expect(page.locator("main")).to_contain_text("push on main")
    rows = page.locator("#jobs tbody tr")
    expect(rows.first).to_contain_text("deploy")
    expect(rows.first).to_contain_text("changed its mind")
    assert rows.first.locator("td .bub").all_inner_texts() == ["passed", "failed", "passed"]
    assert rows.nth(1).locator("td").all_inner_texts()[2:] == ["not repeated", "not repeated"]


def test_tests_of_a_run(open_page: OpenPage) -> None:
    page = open_page("#run-44")
    assert page.locator("#totals .try").all_inner_texts()[0].split("\n")[0] == "Try 1"
    expect(page.locator("#totals .try").first).to_contain_text("65 passed")
    expect(page.locator("#totals .try").first).to_contain_text("1 failed")
    rows = page.locator("#tests tbody tr")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("Checkout > pays [firefox]")


def test_each_try_has_its_address_on_github(open_page: OpenPage) -> None:
    jobs = open_page("#run-44").locator("#jobs")
    link = jobs.get_by_role("link", name="Try 2 on GitHub")
    expect(link).to_have_attribute("href", "https://github.com/me/shop/actions/runs/44/attempts/2")


def test_ended_in_failure(open_page: OpenPage) -> None:
    page = open_page("#run-45")
    expect(page.get_by_role("heading", level=1)).to_have_text("2 jobs ended in failure")


def test_everything_passed(open_page: OpenPage) -> None:
    page = open_page("#run-20")
    expect(page.get_by_role("heading", level=1)).to_have_text("Everything passed")
    expect(page.locator("main")).to_contain_text("no test report, so only its jobs are known")


def test_failed_test_without_a_failed_job(open_page: OpenPage) -> None:
    page = open_page("#run-110")
    expect(page.get_by_role("heading", level=1)).to_have_text("1 test ended in failure")


def test_run_with_nothing_to_compare(open_page: OpenPage) -> None:
    page = open_page("#run-999")
    expect(page.get_by_role("heading", level=1)).to_have_text("Nothing to compare in this run")
    expect(page.get_by_role("link", name="Open on GitHub")).to_be_visible()


def test_address_that_does_not_exist(open_page: OpenPage) -> None:
    for address in ("#run-5555", "#test-000000000000", "#job-x", "#constructor", "#%"):
        page = open_page(address)
        expect(page.get_by_role("heading", level=1)).to_have_text("We could not find that")
    page.get_by_role("link", name="Go home").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("3 jobs need a look")


def test_back_keeps_the_filters_and_the_place(open_page: OpenPage) -> None:
    page = open_page()
    page.get_by_role("button", name="Tests", exact=True).click()
    page.get_by_label("Search tests").fill("usual")
    page.get_by_role("button", name="Show 48 more").click()
    row = page.locator("#list .row").nth(40)
    row.scroll_into_view_if_needed()
    place = page.evaluate("scrollY")
    assert place > 500
    row.click()
    expect(page).to_have_title(re.compile(r"^usual 41 · CI Flakiness$"))
    expect(page.locator("#main")).to_be_focused()
    assert page.evaluate("scrollY") == 0
    page.go_back()
    expect(page.get_by_label("Search tests")).to_have_value("usual")
    expect(page.locator("#list .row")).to_have_count(60)
    expect(page.locator("#main")).to_be_focused()
    assert abs(page.evaluate("scrollY") - place) < 5
