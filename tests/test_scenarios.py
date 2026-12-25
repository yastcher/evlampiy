"""Gherkin scenarios from `tests/features`.

Their steps live in `tests/bdd_steps.py`, `tests/bdd_voice_steps.py` and `tests/bdd_language_steps.py`.
"""

from pytest_bdd import scenarios

scenarios("features")
