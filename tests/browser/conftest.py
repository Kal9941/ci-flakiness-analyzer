"""The dashboard opened from disk. Any request, or any error in the console, fails the test."""

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from playwright.sync_api import ConsoleMessage, Dialog, Page, Request, expect

from flakiness.dashboard import Dashboard
from flakiness.report.dashboard import render_dashboard
from tests.browser.history import synthetic

OpenPage = Callable[..., Page]

expect.set_options(timeout=3000)


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if Path(__file__).parent in item.path.parents:
            item.add_marker(pytest.mark.browser)


@pytest.fixture(scope="session")
def dashboard_file(tmp_path_factory: pytest.TempPathFactory) -> Path:
    file = tmp_path_factory.mktemp("dashboard") / "index.html"
    file.write_text(render_dashboard(synthetic()), encoding="utf-8", newline="\n")
    return file


@pytest.fixture
def open_page(page: Page, dashboard_file: Path, tmp_path: Path) -> Iterator[OpenPage]:
    problems: list[str] = []

    def on_message(message: ConsoleMessage) -> None:
        if message.type in ("error", "warning"):
            problems.append(message.text)

    def on_dialog(dialog: Dialog) -> None:
        problems.append(f"dialog: {dialog.message}")
        dialog.dismiss()

    def on_request(request: Request) -> None:
        if not request.url.startswith(("file:", "data:")):
            problems.append(request.url)

    page.set_default_timeout(3000)
    page.on("console", on_message)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("dialog", on_dialog)
    page.on("request", on_request)

    def open_it(address: str = "", dashboard: Dashboard | None = None) -> Page:
        file = dashboard_file
        if dashboard:
            file = tmp_path / "other.html"
            file.write_text(render_dashboard(dashboard), encoding="utf-8", newline="\n")
        page.goto(f"{file.as_uri()}{address}")
        return page

    yield open_it
    assert problems == []
