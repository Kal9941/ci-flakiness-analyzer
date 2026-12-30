from pathlib import Path

import pytest

from flakiness.collector import Target
from flakiness.config import ConfigError, read_config

ROOT = Path(__file__).parent.parent


def written(folder: Path, text: str, encoding: str = "utf-8") -> Path:
    file = folder / "flakiness.toml"
    file.write_text(text, encoding=encoding)
    return file


# "utf-8-sig": the byte order mark that some Windows editors write.
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_config_values_and_defaults(tmp_path: Path, encoding: str) -> None:
    text = """
[[repository]]
name = "owner/one"

[[repository]]
name = "owner/two.x"
artifacts = ["junit*", "reports-api"]
aliases = { reports-api = "junit-api" }
ignore_jobs = ["Commit messages", "ping *"]
"""
    assert read_config(written(tmp_path, text, encoding)) == (
        Target("owner/one", ("junit*",), {}),
        Target(
            "owner/two.x",
            ("junit*", "reports-api"),
            {"reports-api": "junit-api"},
            ("Commit messages", "ping *"),
        ),
    )


ONE = '[[repository]]\nname = "a/b"\n'


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("", "no [[repository]]"),
        ("not toml [", "not valid TOML"),
        ("repository = 1", "no [[repository]]"),
        ("repository = [1]", "repository 1"),
        ("[[repository]]", "repository 1: name"),
        ('[[repository]]\nname = "no-owner"', "repository 1: name"),
        ('[[repository]]\nname = "a/b/../c"', "repository 1: name"),
        ('[[repository]]\nname = "a/.."', "repository 1: name"),
        (ONE + 'artifact = ["x"]', "a/b: unknown key artifact"),
        (ONE + "artifacts = []", "a/b: artifacts"),
        (ONE + 'artifacts = "junit"', "a/b: artifacts"),
        (ONE + 'artifacts = [""]', "a/b: artifacts"),
        (ONE + "aliases = { x = 1 }", "a/b: aliases"),
        (ONE + 'aliases = ["x"]', "a/b: aliases"),
        (ONE + 'ignore_jobs = "x"', "a/b: ignore_jobs has to be a list of names"),
        (ONE + "ignore_jobs = [1]", "a/b: ignore_jobs has to be a list of names"),
        (ONE + 'ignore_jobs = [""]', "a/b: ignore_jobs has to be a list of names"),
        (ONE + '[[repository]]\nname = "A/B"', "A/B: repeated"),
        ("other = 1\n" + ONE, "unknown key other"),
    ],
)
def test_invalid_config(tmp_path: Path, text: str, problem: str) -> None:
    with pytest.raises(ConfigError) as caught:
        read_config(written(tmp_path, text))
    assert str(caught.value).startswith(f"flakiness.toml: {problem}")


def test_config_of_this_repository_is_valid() -> None:
    targets = {target.name: target for target in read_config(ROOT / "flakiness.toml")}
    assert len(targets) == 10
    assert "Commit messages*" in targets["Kal9941/app-save-the-stickman"].ignore_jobs
    # They depend on the GitHub API, not on the code.
    assert "Daily history*" in targets["Kal9941/ci-flakiness-analyzer"].ignore_jobs


def test_no_job_to_ignore(tmp_path: Path) -> None:
    (target,) = read_config(written(tmp_path, ONE + "ignore_jobs = []"))
    assert target.ignore_jobs == ()
