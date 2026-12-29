from pathlib import Path

import pytest
from playwright.sync_api import Browser, Locator, Page, expect

from tests.browser.conftest import OpenPage
from tests.browser.history import HOSTILE, empty, healthy, synthetic


def names(page: Page) -> list[str]:
    return page.locator("#list .row .name").all_inner_texts()


def row(page: Page, name: str) -> Locator:
    return page.locator("#list .row").filter(has=page.get_by_text(name, exact=True))


def show_tests(page: Page) -> None:
    page.get_by_role("button", name="Tests", exact=True).click()


def more_filters(page: Page) -> None:
    page.get_by_text("More filters").click()


def test_opens_on_the_kind_with_more_flaky_items(open_page: OpenPage) -> None:
    page = open_page()
    expect(page.get_by_role("button", name="Jobs", exact=True)).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(page.get_by_role("heading", level=1)).to_have_text("3 jobs need a look")
    expect(page.get_by_role("link", name="Home", exact=True)).to_have_attribute(
        "aria-current", "page"
    )


def test_conclusion_has_the_numbers_of_the_data(open_page: OpenPage) -> None:
    data = synthetic()
    page = open_page()
    for kind, items in (("jobs", data.jobs), ("tests", data.tests)):
        page.get_by_role("button", name=kind.capitalize(), exact=True).click()
        states = [item.state.value for item in items]
        summary = page.locator("#summary")
        expect(summary).to_contain_text(f"{states.count('flaky')} flaky")
        if states.count("maybe"):
            expect(summary).to_contain_text(f"{states.count('maybe')} maybe flaky")
        expect(summary).to_contain_text(f"{states.count('failed')} failed only")
        calm = len([s for s in states if s not in ("flaky", "maybe", "failed")])
        expect(page.locator("#ring")).to_have_attribute(
            "aria-label", f"{calm} of {len(items)} never failed"
        )


def test_start_here_has_the_first_three(open_page: OpenPage) -> None:
    cards = open_page().locator("#start .pick")
    expect(cards).to_have_count(3)
    expect(cards.first).to_contain_text("ui chrome")
    expect(cards.first).to_contain_text(
        "Failed 7 of 52 times, and passed in the same run, with the same code."
    )


def test_nothing_flaky(open_page: OpenPage) -> None:
    page = open_page(dashboard=healthy())
    expect(page.get_by_role("heading", level=1)).to_have_text("All calm. Nothing flaky here")
    expect(page.locator("#start")).to_have_count(0)
    assert names(page) == ["unit"]


def test_old_failures_are_not_hidden(open_page: OpenPage) -> None:
    chrome = row(open_page(), "ui chrome")
    expect(chrome.get_by_role("img")).to_have_attribute(
        "aria-label", "Last 30 results: 0 failed, 7 older failures"
    )
    expect(chrome).to_contain_text("+ 7 older failures")


def test_order_and_states(open_page: OpenPage) -> None:
    page = open_page()
    assert names(page) == [
        *("ui chrome", "deploy", "build", "notify", "publish"),
        *("night a", "night b", "night c", "unit"),
    ]
    expect(row(page, "deploy")).to_contain_text("Flaky")
    expect(row(page, "build")).to_contain_text("Maybe flaky")
    expect(row(page, "notify")).to_contain_text("Failed only")
    expect(row(page, "unit")).to_contain_text("Healthy")
    show_tests(page)
    expect(row(page, "export")).to_contain_text("Getting slower")
    expect(row(page, "search")).to_contain_text("Slow")


@pytest.mark.parametrize(
    ("button", "expected"),
    [
        ("Flaky", ["Checkout > pays [firefox]", "uploads"]),
        ("Failed", ["Checkout > pays [firefox]", "legacy", HOSTILE]),
        ("Slow", ["export", "search"]),
    ],
)
def test_filter_by_state(open_page: OpenPage, button: str, expected: list[str]) -> None:
    page = open_page()
    show_tests(page)
    page.locator("#show").get_by_role("button", name=button, exact=True).click()
    assert names(page) == expected


def test_other_filters(open_page: OpenPage) -> None:
    page = open_page()
    more_filters(page)
    page.get_by_label("Repository").select_option("me/api")
    assert names(page) == ["build"]
    page.get_by_label("Repository").select_option("me/shop")
    page.get_by_label("Workflow").select_option("Nightly")
    assert names(page) == ["night a", "night b", "night c"]
    show_tests(page)
    page.get_by_label("Repository").select_option("")
    page.get_by_label("Report or browser").select_option("junit-ui · webkit")
    assert names(page) == ["Checkout > pays [webkit]"]


def test_search_with_a_repository(open_page: OpenPage) -> None:
    page = open_page()
    show_tests(page)
    more_filters(page)
    page.get_by_label("Repository").select_option("me/shop")
    page.get_by_label("Search tests").fill("PAYS")
    assert names(page) == ["Checkout > pays [firefox]", "Checkout > pays [webkit]"]
    expect(page.get_by_label("Search tests")).to_be_focused()


def test_period_counts_from_the_newest_run(open_page: OpenPage) -> None:
    page = open_page()
    more_filters(page)
    page.get_by_label("Period").select_option("7")
    # The night runs ended on day 30, the API on day 36 and the shop on day 45.
    assert names(page) == ["ui chrome", "deploy", "notify", "publish", "unit"]
    expect(page.get_by_role("status")).to_contain_text("use the whole history")
    chrome = row(page, "ui chrome")
    expect(chrome).to_contain_text("Flaky")
    expect(chrome).not_to_contain_text("older")
    expect(chrome.locator(".strip i:not(.n)")).to_have_count(7)


def test_no_match(open_page: OpenPage) -> None:
    page = open_page()
    page.get_by_label("Search jobs").fill("zzz")
    expect(page.locator("#list")).to_contain_text("Nothing here")
    page.get_by_role("button", name="Clear filters").click()
    assert len(names(page)) == 9
    expect(page.get_by_label("Search jobs")).to_have_value("")


def test_long_list_grows(open_page: OpenPage) -> None:
    page = open_page()
    show_tests(page)
    assert len(names(page)) == 12
    page.get_by_role("button", name="Show 50 more").click()
    assert len(names(page)) == 62
    expect(page.locator("#list .row").nth(12)).to_be_focused()
    page.get_by_role("button", name="Show 6 more").click()
    assert len(names(page)) == 68
    expect(page.get_by_role("button", name="more")).to_have_count(0)


def test_weekly_failure_rate(open_page: OpenPage) -> None:
    page = open_page()
    show_tests(page)
    weeks = page.locator("#rates li")
    expect(weeks).to_have_count(len(synthetic().overview.trend.weeks))
    expect(weeks.first).to_contain_text("No data")
    expect(weeks.last).to_contain_text("%")


def test_little_data_has_no_rate(open_page: OpenPage) -> None:
    page = open_page(dashboard=healthy())
    # The last week has 1 result.
    expect(page.locator("#rates li").last).to_contain_text("Not enough data")
    expect(page.locator("#rates li").last).not_to_contain_text("%")


def test_pipeline_duration(open_page: OpenPage) -> None:
    page = open_page()
    expect(page.locator("#durations li")).to_have_count(0)
    page.get_by_label("Pipeline").select_option("me/shop · CI")
    expect(page.locator("#durations li").last).to_contain_text("4 min")
    expect(page.get_by_label("Pipeline")).to_be_focused()


def test_no_run(open_page: OpenPage) -> None:
    page = open_page(dashboard=empty())
    expect(page.get_by_role("heading", level=1)).to_have_text("No run collected yet")
    expect(page.locator("main")).to_contain_text("flakiness collect")
    expect(page.locator("footer")).to_contain_text("2 imported reports left out: they have no run.")


def test_runs_without_a_test_report(open_page: OpenPage) -> None:
    page = open_page(dashboard=healthy())
    show_tests(page)
    expect(page.get_by_role("heading", level=1)).to_have_text("No test report yet")
    page.get_by_role("button", name="Jobs", exact=True).click()
    assert names(page) == ["unit"]


def test_footer(open_page: OpenPage) -> None:
    footer = open_page().locator("footer")
    expect(footer).to_contain_text("61 runs, 6 Oct 2026 to 19 Nov 2026 (UTC).")
    expect(footer).to_contain_text("2 jobs ignored by the configuration.")
    expect(footer).to_contain_text("1 imported report left out: it has no run.")


def test_without_javascript(browser: Browser, dashboard_file: Path) -> None:
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(dashboard_file.as_uri())
    expect(page.locator("noscript code")).to_have_text("flakiness report --format html")
    expect(page.locator("noscript code")).to_be_visible()
    context.close()
