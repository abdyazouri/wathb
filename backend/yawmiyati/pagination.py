"""Lists the apps in the stores read only the first page of (they show `results` and never ask for `next`).

With 20 a page an admin saw only the twenty newest workers, and a business only its first twenty applicants. The answer
keeps the same shape. The opportunities list is not one of these: the apps load its next pages as the worker scrolls.
"""
from rest_framework.pagination import PageNumberPagination


class WholeListPagination(PageNumberPagination):
    """An admin's workers and businesses: two queries however many there are."""
    page_size = 500


class ApplicantsPagination(PageNumberPagination):
    """Applications: each row still counts the worker's attendance, so fewer to a page."""
    page_size = 100
