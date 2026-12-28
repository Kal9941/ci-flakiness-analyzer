"""The file that says which repositories to collect."""

import re
import tomllib
from collections.abc import Iterable
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from flakiness.collector import Target
from flakiness.models import Result, Subject

# Also the last part of an address: ".." would leave it.
NAME = re.compile(r"[\w-]+/(?!\.{1,2}$)[\w.-]+", re.ASCII)


class ConfigError(Exception):
    """The configuration cannot be used."""


def read_config(path: Path) -> tuple[Target, ...]:
    try:
        # "utf-8-sig": some Windows editors write a byte order mark.
        config = tomllib.loads(path.read_text(encoding="utf-8-sig"))
        return _targets(config)
    except ConfigError as error:
        raise ConfigError(f"{path.name}: {error}") from error
    except ValueError as error:
        raise ConfigError(f"{path.name}: not valid TOML: {error}") from error
    except OSError as error:
        raise ConfigError(f"{path.name}: cannot be read: {error.strerror or error}") from error


def without_ignored(
    results: Iterable[Result], targets: Iterable[Target]
) -> tuple[list[Result], int]:
    """The results of the jobs to compare, and how many jobs were left out."""
    patterns = {target.name.lower(): target.ignore_jobs for target in targets}
    kept: list[Result] = []
    ignored: set[Subject] = set()
    for result in results:
        job = result.subject
        if any(fnmatchcase(job.name, p) for p in patterns.get(job.repository.lower(), ())):
            ignored.add(job)
        else:
            kept.append(result)
    return kept, len(ignored)


def _targets(config: dict[str, Any]) -> tuple[Target, ...]:
    items = config.pop("repository", None)
    _no_more_keys(config)
    if not isinstance(items, list) or not items:
        raise ConfigError("no [[repository]]")
    targets: list[Target] = []
    for number, item in enumerate(items, 1):
        name = item.pop("name", None) if isinstance(item, dict) else None
        if not isinstance(name, str) or not NAME.fullmatch(name):
            raise ConfigError(f"repository {number}: name has to be owner/name")
        try:
            targets.append(_target(name, item))
        except ConfigError as error:
            raise ConfigError(f"{name}: {error}") from error
        # GitHub does not tell upper from lower case.
        if name.lower() in {t.name.lower() for t in targets[:-1]}:
            raise ConfigError(f"{name}: repeated")
    return tuple(targets)


def _target(name: str, item: dict[str, Any]) -> Target:
    artifacts = item.pop("artifacts", ["junit*"])
    aliases = item.pop("aliases", {})
    ignore_jobs = item.pop("ignore_jobs", [])
    _no_more_keys(item)
    if not isinstance(artifacts, list) or not artifacts or not all(map(_is_name, artifacts)):
        raise ConfigError("artifacts has to be a list of names")
    if not isinstance(aliases, dict) or not all(map(_is_name, aliases.values())):
        raise ConfigError("aliases has to be a table of names")
    if not isinstance(ignore_jobs, list) or not all(map(_is_name, ignore_jobs)):
        raise ConfigError("ignore_jobs has to be a list of names")
    return Target(name, tuple(artifacts), aliases, tuple(ignore_jobs))


def _is_name(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip()) and value.isprintable()


def _no_more_keys(table: dict[str, Any]) -> None:
    if table:
        raise ConfigError(f"unknown key {next(iter(table))}")
