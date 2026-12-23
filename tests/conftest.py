"""No test may start the OpenCode of this PC, because that would call a real model."""

import shutil

import pytest


@pytest.fixture(autouse=True)
def no_real_agent(monkeypatch):
    which = shutil.which
    monkeypatch.setattr(
        shutil,
        "which",
        lambda name, *args, **kwargs: None if name == "opencode" else which(name, *args, **kwargs),
    )
