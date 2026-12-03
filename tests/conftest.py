"""Settings shared by every test."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True, scope="session")
def _no_personal_git_config(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Run every git command with an empty global config.

    A developer's global ignore file (for example one listing ``.env``) changed which planted files git
    tracked, so a test passed on one machine and failed on another. Tests that commit pass their own
    identity with ``-c``.
    """
    empty = Path(tmp_path_factory.mktemp("git-config")) / "gitconfig"
    empty.write_text("", encoding="utf-8")
    previous = os.environ.get("GIT_CONFIG_GLOBAL")
    os.environ["GIT_CONFIG_GLOBAL"] = str(empty)
    yield
    if previous is None:
        os.environ.pop("GIT_CONFIG_GLOBAL", None)
    else:
        os.environ["GIT_CONFIG_GLOBAL"] = previous
