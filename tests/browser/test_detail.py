import re
from dataclasses import replace
from datetime import timedelta

from playwright.sync_api import Page, expect

from flakiness.dashboard import Item, dashboard, key
from flakiness.overview import History
from tests.browser.conftest import OpenPage
from tests.browser.history import HOSTILE, SAID, START, job, results, runs, synthetic
from tests.browser.history import test as case

DATA = synthetic()


def find(name: str, project: str = "") -> Item:
    (item,) = (
        item
        for item in (*DATA.tests, *DATA.jobs)
        if (item.subject.name, item.subject.project) == (name, project)
    )
    return item


def address(name: str, project: str = "") -> str:
    item = find(name, project)
    return f"#{'test' if item.subject.artifact else 'job'}-{item.key}"


def expect_heading(page: Page, text: str) -> None:
    expect(page.get_by_role("heading", level=1)).to_have_text(text)


def test_three_clicks_from_home_to_github(open_page: OpenPage) -> None:
    page = open_page()
    page.locator("#start .pick").nth(1).click()
    expect_heading(page, "deploy")
    page.get_by_role("link", name="Run of 18 Nov").first.click()
    link = page.get_by_role("link", name="Open on GitHub")
    expect(link).to_have_attribute("href", "https://github.com/me/shop/actions/runs/44")
    expect(link).to_have_attribute("rel", "noreferrer")


def test_tries_of_a_run_in_order(open_page: OpenPage) -> None:
    page = open_page(address("deploy"))
    tries = page.locator("#evidence .try").first.locator(".bub")
    assert tries.all_inner_texts() == ["Try 1 passed", "Try 2 failed", "Try 3 passed"]
    expect(page.locator("main")).to_contain_text(find("deploy").reason)


def test_only_the_newest_evidence(open_page: OpenPage) -> None:
    page = open_page(address("ui chrome"))
    expect(page.locator("#evidence .try")).to_have_count(5)
    expect(page.locator("#evidence .try").first).to_contain_text("Run of 12 Oct")
    expect(page.locator("#evidence")).to_contain_text("and 2 more")


def test_two_runs_of_the_same_code(open_page: OpenPage) -> None:
    page = open_page(address("build"))
    expect(page.locator("#evidence .try")).to_have_count(1)
    expect(page.get_by_role("link", name="Failed run")).to_have_attribute("href", "#run-101")
    expect(page.get_by_role("link", name="Passed run")).to_have_attribute("href", "#run-102")


def test_every_result_opens_its_run(open_page: OpenPage) -> None:
    page = open_page(address("uploads"))
    results = page.locator("#results a")
    expect(results).to_have_count(25)
    retried = page.get_by_role("link", name="17 Nov, try 1: passed after 1 failed try")
    expect(retried).to_have_text("!")
    retried.click()
    expect(page).to_have_url(re.compile("#run-43$"))


def test_rate_only_with_enough_data(open_page: OpenPage) -> None:
    page = open_page(address("deploy"))
    expect(page.locator("#facts")).to_contain_text("2.1%")
    page = open_page(address(HOSTILE))
    expect(page.locator("#facts")).to_contain_text("Not enough data")
    expect(page.locator("#facts")).not_to_contain_text("%")


def test_messages_in_groups(open_page: OpenPage) -> None:
    page = open_page(address("legacy"))
    groups = page.locator("#messages .card")
    expect(groups).to_have_count(2)
    expect(groups.first).to_contain_text("2 times, last on 5 Nov")
    expect(groups.first.locator("pre")).to_have_text("timeout after 45s")
    expect(groups.last).to_contain_text("Once, on 6 Nov")


def test_hostile_text_is_shown(open_page: OpenPage) -> None:
    page = open_page(address(HOSTILE))
    expect_heading(page, HOSTILE)
    assert page.locator("#messages pre").text_content() == SAID
    expect(page.locator("main img")).to_have_count(0)


def test_job_sends_to_the_log(open_page: OpenPage) -> None:
    page = open_page(address("publish"))
    expect(page.locator("main")).to_contain_text("Its log is on GitHub")
    expect(page.locator("#messages")).to_have_count(0)


def test_the_same_test_in_another_browser(open_page: OpenPage) -> None:
    page = open_page(address("pays", "firefox"))
    page.locator("#siblings").get_by_role("link", name="junit-ui · webkit").click()
    expect_heading(page, "Checkout > pays [webkit]")
    expect(page.locator("#siblings")).to_contain_text("failed 1 of 27")


def test_slow_test_shows_its_time(open_page: OpenPage) -> None:
    page = open_page(address("search"))
    expect(page.locator("#facts")).to_contain_text("9.00 s")
    expect(page.locator("#seconds li").last).to_contain_text("9 s")


def test_no_screen_shows_a_missing_value(open_page: OpenPage) -> None:
    page = open_page()
    broken = re.compile(r"\b(undefined|NaN|null|Infinity|Invalid Date)\b")
    addresses = [
        *(f"#test-{item.key}" for item in DATA.tests),
        *(f"#job-{item.key}" for item in DATA.jobs),
        *(f"#run-{run.id}" for run in DATA.runs),
    ]
    assert len(addresses) == 138
    for one in addresses:
        page.evaluate("address => { location.hash = address; }", one)
        page.wait_for_function("document.activeElement?.id === 'main'")
        text = page.locator("body").inner_text()
        assert not broken.search(text), one
        assert "We could not find that" not in text, one
        page.evaluate("document.activeElement.blur()")


def test_state_of_the_same_test_elsewhere(open_page: OpenPage) -> None:
    browsers = {"chrome": "P", "firefox": "R", "webkit": "S", "edge": "F"}
    found = [
        r
        for browser, letter in browsers.items()
        for r in results(case("pays", browser), range(21, 23), {21: letter, 22: letter})
    ]
    stored = [run for run in runs() if run.id in (21, 22)]
    page = open_page(
        f"#test-{key(case('pays', 'chrome'))}", dashboard(found, [], stored, [], History(2))
    )
    lines = page.locator("#siblings .try")
    assert [text.replace("\n", " ") for text in lines.all_inner_texts()] == [
        "junit-ui · edge failed 2 of 2",
        "junit-ui · firefox passed only after failed tries",
        "junit-ui · webkit never ran",
    ]
    marks = lines.locator(".ic").evaluate_all("marks => marks.map(mark => mark.className)")
    # "Failed only" has the same quiet mark as on the other screens.
    assert marks == ["ic s", "ic f", "ic s"]


def test_what_never_ran_is_not_healthy(open_page: OpenPage) -> None:
    page = open_page(f"#test-{key(case('later'))}")
    expect(page.locator(".hero .tag")).to_have_text("Never ran")


def test_a_late_try_has_its_own_date(open_page: OpenPage) -> None:
    (stored,) = [run for run in runs() if run.id == 1]
    late = replace(stored.attempts[1], started_at=START + timedelta(days=40))
    stored = replace(stored, attempts=(stored.attempts[0], late))
    first, second = results(job("deploy"), [1], {1: "FP"})
    found = [first, replace(second, at=late.started_at)]
    built = dashboard([], found, [stored], [], History(1))
    page = open_page(f"#job-{key(job('deploy'))}", built)
    expect(page.locator("#results a").last).to_have_attribute("title", "14 Nov, try 2: passed")
    page = open_page("#overview", built)
    page.get_by_text("More filters").click()
    page.get_by_label("Period").select_option("7")
    expect(page.locator("#list .row")).to_have_count(1)
    expect(page.locator("#list .strip i:not(.n)")).to_have_count(1)
