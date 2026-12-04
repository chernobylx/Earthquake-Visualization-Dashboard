"""Shared fixtures."""
import pytest

from earthquake_dashboard import data_loader


@pytest.fixture(autouse=True)
def no_answers_left_over_from_another_test():
    """The loader remembers what USGS said. A faked answer must not be served
    to the next test that asks the same question.
    """
    data_loader.clear_cache()
    yield
    data_loader.clear_cache()
