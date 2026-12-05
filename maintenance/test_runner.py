"""Acceptance gaps must fail CI rather than disappear as expected failures."""
from django.test.runner import DiscoverRunner


class AcceptanceRunner(DiscoverRunner):
    def suite_result(self, suite, result, **kwargs):
        return super().suite_result(suite, result, **kwargs) + len(result.expectedFailures)
