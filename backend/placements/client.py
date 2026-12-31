"""Placements, phase 7 (docs/PLACEMENTS.md, section 12, isolation): what a client that does not know placements may
receive, and the helpers every existing list uses to leave placement items out.

A placement item is: a generated day (JobListing.placement_seat set) with its application, assignment, attendance,
completion, wage and declarations; a dispute on such a day; a notification or an audit event about any of them or about
a placement model. The released Android and iPhone versions never receive one: with PLACEMENTS_ENABLED off nothing
does, and with it on only a client that declares itself aware does, by sending the header `X-Wathb-Placements: 1`
(the phase 8 apps). Everything else that is counted or listed outside the institution's own pages (public figures,
observer metrics, the pilot summary, the Fund) leaves placement items out always.
"""
from django.db.models import CharField, Q
from django.db.models.functions import Cast

HEADER = "X-Wathb-Placements"
PLACEMENT_MODELS = ("Placement", "PlacementApplication", "PlacementSeat", "PlacementAbsence", "TerminationRequest",
                    "PeriodPay", "PeriodPayDay", "PayExtensionRequest", "WorkerQualification", "QualificationConsent",
                    "QualificationCheck", "Speciality")
PLACEMENT_ACTION_PREFIXES = ("placement_", "seat_", "period_pay_", "termination_", "extension_", "qualification_",
                             "candidate", "speciality_", "host_kind")


def knows_placements(request):
    """True for a client that declared it understands placement items, while the setting is on."""
    from placements.services import enabled
    if request is None or not enabled():
        return False
    return (request.headers.get(HEADER) or "").strip() == "1"


def without_generated(qs, prefix=""):
    """Leaves the generated days out: prefix "" for listings, "job__" for applications or assignments,
    "assignment__job__" for wages and disputes."""
    return qs.filter(**{f"{prefix}placement_seat__isnull": True})


def for_client(qs, request, prefix=""):
    return qs if knows_placements(request) else without_generated(qs, prefix)


def _generated_ids(model, field):
    return model.objects.filter(**{f"{field}placement_seat__isnull": False}).annotate(s=Cast("pk", CharField())).values("s")


def placement_notifications_q():
    """Notifications about a placement model or about a generated day's assignment, wage or listing."""
    from assignments.models import Assignment
    from jobs.models import JobListing
    from wages.models import WageObligation
    return (Q(related_model__in=PLACEMENT_MODELS)
            | Q(related_model="Assignment", related_id__in=_generated_ids(Assignment, "job__"))
            | Q(related_model="WageObligation", related_id__in=_generated_ids(WageObligation, "assignment__job__"))
            | Q(related_model="JobListing", related_id__in=_generated_ids(JobListing, "")))


def notifications_for_client(qs, request):
    return qs if knows_placements(request) else qs.exclude(placement_notifications_q())


def placement_audit_q():
    """Audit events about a placement model, a placement action, or a generated day's records."""
    from assignments.models import Assignment
    from jobs.models import JobListing
    from wages.models import PaymentDeclaration, WageObligation
    q = Q(model_name__in=PLACEMENT_MODELS)
    for prefix in PLACEMENT_ACTION_PREFIXES:
        q |= Q(action__startswith=prefix)
    q |= Q(model_name="Assignment", object_id__in=_generated_ids(Assignment, "job__"))
    q |= Q(model_name="WageObligation", object_id__in=_generated_ids(WageObligation, "assignment__job__"))
    q |= Q(model_name="JobListing", object_id__in=_generated_ids(JobListing, ""))
    q |= Q(model_name="PaymentDeclaration", object_id__in=_generated_ids(PaymentDeclaration, "wage_obligation__assignment__job__"))
    from assignments.models import AttendanceRecord, CompletionRecord
    from disputes.models import Dispute
    from jobs.models import JobApplication
    q |= Q(model_name="AttendanceRecord", object_id__in=_generated_ids(AttendanceRecord, "assignment__job__"))
    q |= Q(model_name="CompletionRecord", object_id__in=_generated_ids(CompletionRecord, "assignment__job__"))
    q |= Q(model_name="Dispute", object_id__in=_generated_ids(Dispute, "assignment__job__"))
    q |= Q(model_name="JobApplication", object_id__in=_generated_ids(JobApplication, "job__"))
    return q


def audit_for_client(qs, request):
    return qs if knows_placements(request) else qs.exclude(placement_audit_q())
