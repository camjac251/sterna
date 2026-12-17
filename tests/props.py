"""Deterministic, bounded property tests with historical fix provenance."""

from hypothesis import given, settings, strategies as st

property_settings = settings(derandomize=True, database=None, deadline=None, max_examples=40)


def fixes(*commits: str):
    """Attach historical fix IDs without wrapping the test or changing discovery."""
    def mark(test):
        test.fixes = commits
        return test
    return mark
