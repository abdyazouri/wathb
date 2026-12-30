"""Placements, phase 1 (docs/PLACEMENTS.md, section 7): a worker's structured qualification, the admin-managed list of
specialities, the two consents and the per-programme document check.

Trust has three visible levels and never a score: DECLARED (the worker typed it), DOCUMENT_CHECKED (a MANAGER or ME
member of the institution, or the Wathb admin, saw the certificate and marked it checked, per programme, with who and
when; it never depends on an uploaded file) and PROVEN_BY_WORK (verified days in the same category, a count).
Nothing here orders or ranks workers. National ID is still not collected."""
import os
import uuid

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Speciality(models.Model):
    """A field of qualification, managed by the admin (placements.admin_api), the same shape as jobs.Category. Records
    keep the code; a stopped speciality is left out of new choices and old records still show it. category: the
    jobs.Category code whose verified days count as proof by work for this speciality (empty: none)."""

    code = models.CharField(max_length=20, unique=True, editable=False)
    name_ar = models.CharField(max_length=60)
    name_en = models.CharField(max_length=60)
    category = models.CharField(max_length=20, blank=True, default="", db_default="",
                                help_text="A jobs.Category code: its verified days prove this speciality by work.")
    sort_order = models.PositiveIntegerField(default=0)
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "pk"]
        verbose_name_plural = "specialities"

    def __str__(self):
        return f"{self.code} ({self.name_ar})"


class EducationLevel(models.TextChoices):
    NONE = "NONE", "بلا شهادة"
    VOCATIONAL = "VOCATIONAL", "تدريب مهني"
    DIPLOMA = "DIPLOMA", "دبلوم"
    BACHELOR = "BACHELOR", "بكالوريوس"
    POSTGRADUATE = "POSTGRADUATE", "دراسات عليا"


def _document_upload_path(instance, filename):
    ext = os.path.splitext(filename)[1].lower()
    return f"qualifications/{instance.worker_id}/{uuid.uuid4()}{ext}"


class WorkerQualification(models.Model):
    """One per worker, all of it optional. The reference is a past host; when its phone belongs to a Wathb business
    account the institution sees it as linked (placements.services.reference_business), never the number itself.
    The document is stored as payment evidence files are (MEDIA_ROOT) and uploaded only while
    QUALIFICATION_DOCUMENTS_ENABLED is on and the worker has given the document consent."""

    worker = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="qualification")
    education_level = models.CharField(max_length=15, choices=EducationLevel.choices, default=EducationLevel.NONE,
                                       db_default=EducationLevel.NONE)
    speciality = models.ForeignKey(Speciality, on_delete=models.PROTECT, null=True, blank=True,
                                   related_name="qualifications")
    graduation_year = models.PositiveSmallIntegerField(null=True, blank=True,
                                                       validators=[MinValueValidator(1950), MaxValueValidator(2100)])
    years_experience = models.PositiveSmallIntegerField(null=True, blank=True, validators=[MaxValueValidator(60)])
    syndicate_name = models.CharField(max_length=200, blank=True, default="", db_default="")
    syndicate_number = models.CharField(max_length=60, blank=True, default="", db_default="")
    reference_name = models.CharField(max_length=200, blank=True, default="", db_default="")
    reference_phone = models.CharField(max_length=20, blank=True, default="", db_default="",
                                       help_text="E.164 when it is a Palestinian mobile; shown to nobody but the worker.")
    document = models.FileField(upload_to=_document_upload_path, blank=True, default="")
    document_name = models.CharField(max_length=255, blank=True, default="", db_default="")
    document_content_type = models.CharField(max_length=100, blank=True, default="", db_default="")
    document_size = models.PositiveBigIntegerField(null=True, blank=True)
    document_uploaded_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Qualification of {self.worker_id}"

    @property
    def has_document(self):
        return bool(self.document)


class ConsentKind(models.TextChoices):
    """The two consents of section 7, separate from the versioned app consent (accounts.consent) and from each other.
    DOCUMENT_UPLOAD: before uploading a certificate (who may see it). CANDIDATE_VISIBILITY: to be visible to
    institutions as a candidate for their programmes' lists; off by default."""
    DOCUMENT_UPLOAD = "DOCUMENT_UPLOAD", "رفع المستند"
    CANDIDATE_VISIBILITY = "CANDIDATE_VISIBILITY", "الظهور للمؤسسات كمرشَّح"


class QualificationConsent(models.Model):
    """One record per answer: given (withdrawn_at empty) or withdrawn. The current state is the latest record of the
    kind (placements.services.consent_state). Records are never edited or deleted."""

    worker = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="qualification_consents")
    kind = models.CharField(max_length=25, choices=ConsentKind.choices)
    text_version = models.PositiveSmallIntegerField(help_text="placements.consent: the text the worker saw.")
    given = models.BooleanField()
    recorded_at = models.DateTimeField(auto_now_add=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ["recorded_at", "pk"]

    def __str__(self):
        return f"{self.kind} {'given' if self.given else 'withdrawn'} by {self.worker_id}"


class QualificationCheck(models.Model):
    """DOCUMENT_CHECKED for one programme: a MANAGER or ME member of its institution, or the Wathb admin, saw the
    worker's certificate (outside the app, or the uploaded file once uploads are on) and marked the qualification
    checked. Who and when are kept; removing the mark deletes the row and is audited."""

    qualification = models.ForeignKey(WorkerQualification, on_delete=models.CASCADE, related_name="checks")
    programme = models.ForeignKey("programmes.Programme", on_delete=models.PROTECT, related_name="qualification_checks")
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    checked_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=300, blank=True, default="", db_default="")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["qualification", "programme"],
                                               name="one_check_per_programme")]
        ordering = ["checked_at", "pk"]

    def __str__(self):
        return f"Check of {self.qualification_id} for programme {self.programme_id}"
