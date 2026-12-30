"""Fixtures for the placements tests (docs/PLACEMENTS.md, phase 1)."""
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from accounts.models import Role, User
from programmes import services
from programmes.models import Eligibility, ProgrammeKind
from programmes.tests.helpers import (  # noqa: F401
    HASH_KEY, make_business, make_day, make_member, make_programme, make_worker,
)

ON = override_settings(PLACEMENTS_ENABLED=True, ELIGIBILITY_HASH_KEY=HASH_KEY)
ON_WITH_DOCUMENTS = override_settings(PLACEMENTS_ENABLED=True, QUALIFICATION_DOCUMENTS_ENABLED=True,
                                      ELIGIBILITY_HASH_KEY=HASH_KEY)
MEMBER_PASSWORD = "Strong-Pass-2026!"


def make_placement_programme(**overrides):
    overrides.setdefault("kind", ProgrammeKind.PLACEMENT)
    overrides.setdefault("eligibility", Eligibility.LIST)
    return make_programme(**overrides)


def list_worker(programme, worker):
    """The worker on the programme's list, matched (as an upload would do it)."""
    result = services.add_eligible_worker(programme, worker.phone)
    assert result.summary["matched"] == 1, result.summary
    return programme.eligible_workers.get(worker=worker)


def api(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def make_admin(phone="+970599000111"):
    return User.objects.create_user(phone, "Admin-Pass-2026", role=Role.ADMIN, is_verified=True)


def make_funder(phone="+970599000222"):
    return User.objects.create_user(phone, "Funder-Pass-2026", role=Role.FUNDER, is_verified=True)


def sign_in_member(client, member):
    r = client.post(reverse("programmes:login"), {"email": member.user.email, "password": MEMBER_PASSWORD})
    assert r.status_code == 302, r.content[:300]
    return r


def png_file(name="cert.png"):
    from django.core.files.uploadedfile import SimpleUploadedFile
    # the PNG signature and a minimal IHDR: enough for the type sniff
    data = (b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
            + b"\x1f\x15\xc4\x89" + b"\x00" * 64)
    return SimpleUploadedFile(name, data, content_type="image/png")
