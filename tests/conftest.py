import pytest


@pytest.fixture(autouse=True)
def no_forced_alignment(monkeypatch):
    """Keep the 1.2 GB alignment model out of unit tests unless a test opts in."""
    from mofuchart.analysis import alignment

    monkeypatch.setattr(alignment, "available", lambda: False)
