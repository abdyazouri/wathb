"""Admin API of the Wathb Fund (/api/v1/admin/fund/, IsAdminRole). Every money write is audited (fund.services).

Amounts: ILS as {"amount": agorot, "display": «١٢٥ ₪»}; donation currencies as {"amount": minor units,
"currency", "display": "25.00 USD"}.
"""
import datetime
import json

from django.conf import settings
from django.db.models import Count, Sum
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminRole
from fund import chuffed, services
from fund.models import (
    FEE_ACCOUNT, Campaign, CampaignKind, CampaignStatus, CategorySource, Donation, DonationSource, EntryKind,
    OutboxEmail, PoolEntry, TransferBatch,
)
from jobs.models import JobCategory
from yawmiyati.money import format_money

NOT_FOUND = {"detail": "غير موجود."}
ERRORS = {
    "ils_required": "اكتب المبلغ الواصل بالشيكل.",
    "bank_reference_required": "اكتب رقم الحوالة في البنك.",
    "no_donations": "اختر تبرعات للتحويل.",
    "already_transferred": "بعض التبرعات مسجّلة في تحويل سابق.",
    "converted_amount_missing": "بعض التبرعات بلا مبلغ محوّل إلى عملة الحملة. استورد ملف Chuffed أولًا.",
    "nothing_to_split": "لا مبلغ محوّل لتقسيم التحويل عليه.",
    "unknown_category": "فئة غير معروفة.",
    "already_in_pool": "دخل هذا التبرع وعاءه من قبل، ولا تتغيّر فئته.",
    "donor_email_required": "بريد المتبرّع مطلوب.",
    "csv_columns": "الملف يحتاج الأعمدة ID و Email و Donation (تصدير Donation Data من Chuffed).",
}
# Demo only: rough rates to the campaign currency for simulated donations (Chuffed sends the real converted amount).
DEMO_RATES_TO_USD = {"USD": 1.0, "GBP": 1.27, "EUR": 1.08, "AUD": 0.66, "CAD": 0.73, "ILS": 0.27}


def _error(code, http=status.HTTP_400_BAD_REQUEST):
    return Response({"error": code, "detail": ERRORS.get(code, code)}, status=http)


def ils(agorot):
    return {"amount": agorot, "display": format_money(agorot)}


def foreign(amount, currency):
    return {"amount": amount, "currency": currency, "display": services.minor_display(amount, currency)}


def category_label(code):
    return dict(JobCategory.choices).get(code, "")


def campaign_json(c, raised=None, count=None):
    return {"id": c.pk, "title_ar": c.title_ar, "title_en": c.title_en, "kind": c.kind,
            "kind_display": c.get_kind_display(), "status": c.status, "status_display": c.get_status_display(),
            "chuffed_url": c.chuffed_url, "chuffed_campaign_id": c.chuffed_campaign_id, "currency": c.currency,
            "display_target": foreign(c.display_target, c.currency),
            "start_date": c.start_date.isoformat() if c.start_date else None,
            "end_date": c.end_date.isoformat() if c.end_date else None,
            "donations_count": count or 0, "raised": foreign(raised or 0, c.currency)}


def donation_json(d):
    return {"id": d.pk, "campaign_id": d.campaign_id, "campaign": d.campaign.title_ar,
            "chuffed_donation_id": d.chuffed_donation_id, "source": d.source, "source_display": d.get_source_display(),
            "amount": foreign(d.amount, d.currency),
            "converted": foreign(d.converted_amount, d.campaign.currency) if d.converted_amount is not None else None,
            "donated_at": d.donated_at.isoformat(),
            "donor": {"email": d.donor.email, "first_name": d.donor.first_name, "language": d.donor.language},
            "category": d.category, "category_display": category_label(d.category),
            "category_source": d.category_source,
            "state": d.state, "transfer_id": d.transfer_id,
            "ils_received": ils(d.ils_received) if d.ils_received is not None else None,
            "has_reference": bool(d.reference_hash),
            "reference_issued_at": d.reference_issued_at.isoformat() if d.reference_issued_at else None}


def transfer_json(t):
    ids = list(t.donations.values_list("pk", flat=True))
    return {"id": t.pk, "received_on": t.received_on.isoformat(), "ils_received": ils(t.ils_received),
            "bank_reference": t.bank_reference, "donations_count": len(ids), "donation_ids": ids,
            "created_at": t.created_at.isoformat()}


def entry_json(e):
    return {"id": e.pk, "kind": e.kind, "kind_display": EntryKind(e.kind).label, "amount": ils(e.amount),
            "donation_id": e.donation_id, "programme_id": e.programme_id, "note": e.note,
            "created_at": e.created_at.isoformat()}


def _fund():
    from programmes.models import Institution, InstitutionKind
    return Institution.objects.filter(kind=InstitutionKind.WATHB_FUND).order_by("pk").first()


# ── campaigns ───────────────────────────────────────────────────────────────────

class CampaignListView(APIView):
    """GET/POST campaigns/ — {"title_ar", "title_en", "kind", "currency", "display_target"?, "chuffed_url"?,
    "chuffed_campaign_id"?, "start_date"?, "end_date"?}."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        rows = Campaign.objects.annotate(n=Count("donations"), raised=Sum("donations__converted_amount"))
        return Response([campaign_json(c, c.raised, c.n) for c in rows])

    def post(self, request):
        fund = _fund()
        if fund is None:
            return Response({"detail": "أنشئ مؤسسة من نوع «صندوق وَثْب» أولًا."}, status=status.HTTP_400_BAD_REQUEST)
        d = request.data
        title_ar, title_en = (d.get("title_ar") or "").strip(), (d.get("title_en") or "").strip()
        kind, currency = d.get("kind") or CampaignKind.PILOT, (d.get("currency") or "USD").upper()
        target = d.get("display_target") or 0
        if not title_ar or not title_en or kind not in CampaignKind.values or len(currency) != 3 \
                or not isinstance(target, int) or target < 0:
            return Response({"detail": "العنوانان بالعربية والإنجليزية، والنوع، والعملة (٣ أحرف) مطلوبة."},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            start = datetime.date.fromisoformat(d["start_date"]) if d.get("start_date") else None
            end = datetime.date.fromisoformat(d["end_date"]) if d.get("end_date") else None
        except (TypeError, ValueError):
            return Response({"detail": "التواريخ بصيغة YYYY-MM-DD."}, status=status.HTTP_400_BAD_REQUEST)
        campaign = Campaign(fund=fund, title_ar=title_ar[:200], title_en=title_en[:200], kind=kind, currency=currency,
                            display_target=target, chuffed_url=(d.get("chuffed_url") or "").strip(),
                            chuffed_campaign_id=str(d.get("chuffed_campaign_id") or "").strip()[:64],
                            start_date=start, end_date=end)
        try:
            campaign.full_clean()
        except Exception as exc:
            return Response({"detail": "تحقق من البيانات.", "errors": getattr(exc, "message_dict", {})},
                            status=status.HTTP_400_BAD_REQUEST)
        campaign.save()
        services.audit(request.user, "fund_campaign_created", "Campaign", campaign.pk, currency=currency, kind=kind)
        return Response(campaign_json(campaign), status=status.HTTP_201_CREATED)


class CampaignStatusView(APIView):
    """POST campaigns/<id>/status/ {"status": DRAFT | LIVE | CLOSED}."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        campaign = Campaign.objects.filter(pk=pk).first()
        if campaign is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        new = request.data.get("status")
        if new not in CampaignStatus.values:
            return Response({"detail": "الحالة: DRAFT أو LIVE أو CLOSED."}, status=status.HTTP_400_BAD_REQUEST)
        old, campaign.status = campaign.status, new
        campaign.save(update_fields=["status"])
        services.audit(request.user, "fund_campaign_status", "Campaign", campaign.pk, before=old, after=new)
        return Response(campaign_json(campaign))


# ── donations ───────────────────────────────────────────────────────────────────

class DonationListView(APIView):
    """GET donations/?campaign=&category=&state=in_transit|received|unassigned"""
    permission_classes = [IsAdminRole]

    def get(self, request):
        services.apply_fallbacks()
        rows = Donation.objects.select_related("donor", "campaign")
        q = request.query_params
        if q.get("campaign", "").isdigit():
            rows = rows.filter(campaign_id=q["campaign"])
        if q.get("category"):
            rows = rows.filter(category="" if q["category"] == "none" else q["category"])
        state = q.get("state")
        if state == "in_transit":
            rows = rows.filter(transfer__isnull=True)
        elif state == "received":
            rows = rows.filter(transfer__isnull=False)
        elif state == "unassigned":
            rows = rows.filter(transfer__isnull=False, category="")
        return Response([donation_json(d) for d in rows[:500]])


class DonationCategoryView(APIView):
    """POST donations/<id>/category/ {"category"} — set by the admin (source ADMIN)."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        donation = Donation.objects.select_related("donor", "campaign").filter(pk=pk).first()
        if donation is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            services.set_category(donation, request.data.get("category") or "", CategorySource.ADMIN, request.user)
        except services.FundError as exc:
            return _error(str(exc), status.HTTP_409_CONFLICT if str(exc) == "already_in_pool" else 400)
        return Response(donation_json(donation))


class DonationNewReferenceView(APIView):
    """POST donations/<id>/new-reference/ — a new code, emailed through the outbox; the old one stops working."""
    permission_classes = [IsAdminRole]

    def post(self, request, pk):
        donation = Donation.objects.select_related("donor", "campaign").filter(pk=pk).first()
        if donation is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        services.issue_reference(donation, request.user, kind="reference_renewed")
        email = donation.emails.order_by("-pk").first()
        return Response({**donation_json(donation), "outbox_email_id": email.pk if email else None})


class DonationImportView(APIView):
    """POST donations/import/ (multipart: file, campaign) — Chuffed's «Donation Data» CSV; idempotent on ID."""
    permission_classes = [IsAdminRole]

    def post(self, request):
        campaign = Campaign.objects.filter(pk=request.data.get("campaign")).first() \
            if str(request.data.get("campaign", "")).isdigit() else None
        upload = request.FILES.get("file")
        if campaign is None or upload is None or upload.size > 5 * 1024 * 1024:
            return Response({"detail": "اختر الحملة وملف CSV (٥ ميغابايت على الأكثر)."}, status=400)
        try:
            summary = chuffed.import_csv(upload.read().decode("utf-8-sig"), campaign, request.user)
        except UnicodeDecodeError:
            return Response({"detail": "الملف ليس CSV بترميز UTF-8."}, status=400)
        except services.FundError as exc:
            return _error(str(exc))
        return Response(summary)


# ── transfers ───────────────────────────────────────────────────────────────────

class TransferListView(APIView):
    """GET/POST transfers/ — {"received_on", "ils_received" (agorot), "bank_reference", and "donation_ids": [...]
    or "all_in_transit": true (every donation received by Chuffed and not yet transferred)}."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        return Response([transfer_json(t) for t in TransferBatch.objects.prefetch_related("donations")])

    def post(self, request):
        d = request.data
        try:
            received_on = datetime.date.fromisoformat(d.get("received_on") or "")
        except ValueError:
            return Response({"detail": "تاريخ الوصول بصيغة YYYY-MM-DD."}, status=400)
        amount = d.get("ils_received")
        if not isinstance(amount, int) or isinstance(amount, bool):
            return _error("ils_required")
        if d.get("all_in_transit") is True:
            donations = Donation.objects.filter(transfer__isnull=True)
        else:
            ids = d.get("donation_ids")
            if not isinstance(ids, list) or not all(isinstance(i, int) for i in ids):
                return _error("no_donations")
            donations = Donation.objects.filter(pk__in=ids)
            if donations.count() != len(set(ids)):
                return Response(NOT_FOUND, status=404)
        try:
            batch = services.record_transfer(received_on, amount, d.get("bank_reference") or "",
                                             donations.order_by("pk"), request.user)
        except services.FundError as exc:
            return _error(str(exc))
        return Response(transfer_json(batch), status=status.HTTP_201_CREATED)


# ── pools, outbox, settings ─────────────────────────────────────────────────────

class PoolsView(APIView):
    """GET pools/ — balance per category with its entries, the unassigned balance, the in-transit total, the fees."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        services.apply_fallbacks()
        result = []
        for code, label in JobCategory.choices:
            entries = list(PoolEntry.objects.filter(account=code)[:200])
            bal = services.balance(code)
            if entries or bal:
                result.append({"category": code, "label": label, "balance": ils(bal),
                               "entries": [entry_json(e) for e in entries]})
        transit = services.in_transit()
        return Response({
            "categories": result,
            "unassigned": ils(services.unassigned_total()),
            "unassigned_count": Donation.objects.filter(transfer__isnull=False, category="").count(),
            "in_transit": {"count": transit["count"],
                           "by_currency": [foreign(v, k) for k, v in sorted(transit["by_currency"].items())]},
            "fees": ils(services.balance(FEE_ACCOUNT)),
            "fee_percent": services.fund_settings().fee_percent,
        })


class OutboxView(APIView):
    """GET outbox/ — every email the fund would send (nothing leaves the server yet)."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        rows = OutboxEmail.objects.all()[:200]
        return Response([{"id": e.pk, "to_email": e.to_email, "subject": e.subject, "body": e.body, "kind": e.kind,
                          "donation_id": e.donation_id, "created_at": e.created_at.isoformat()} for e in rows])


class FundSettingsView(APIView):
    """GET/PATCH settings/ {"fee_percent" (0–50), "fallback_days" (1–365)}."""
    permission_classes = [IsAdminRole]

    def get(self, request):
        s = services.fund_settings()
        return Response({"fee_percent": s.fee_percent, "fallback_days": s.fallback_days})

    def patch(self, request):
        s = services.fund_settings()
        before = {"fee_percent": s.fee_percent, "fallback_days": s.fallback_days}
        for field, low, high in (("fee_percent", 0, 50), ("fallback_days", 1, 365)):
            if field in request.data:
                value = request.data[field]
                if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                    return Response({"detail": f"{field} من {low} إلى {high}."}, status=400)
                setattr(s, field, value)
        s.save()
        after = {"fee_percent": s.fee_percent, "fallback_days": s.fallback_days}
        services.audit(request.user, "fund_settings_changed", "FundSettings", s.pk, before=before, after=after)
        return Response(after)


# ── demo ────────────────────────────────────────────────────────────────────────

class DemoSimulateDonationView(APIView):
    """POST demo/simulate-donation/ {"email", "first_name", "amount" (minor units), "currency", "category"?} —
    demo service only (DEMO_MODE): a signed payload posted through the real webhook handler."""
    permission_classes = [IsAdminRole]

    def post(self, request):
        if not getattr(settings, "DEMO_MODE", False):
            return Response({"detail": "متاح في الخدمة التجريبية فقط."}, status=status.HTTP_403_FORBIDDEN)
        d = request.data
        campaign = Campaign.objects.filter(status=CampaignStatus.LIVE).order_by("pk").first()
        amount, currency = d.get("amount"), (d.get("currency") or "").upper()
        if campaign is None:
            return Response({"detail": "لا حملة جارية."}, status=400)
        if not isinstance(amount, int) or amount <= 0 or currency not in DEMO_RATES_TO_USD or "@" not in (d.get("email") or ""):
            return Response({"detail": "البريد، والمبلغ (بالسنت)، والعملة (USD أو GBP أو EUR أو AUD أو CAD أو ILS)."},
                            status=400)
        category = d.get("category") or ""
        if category and category not in JobCategory.values:
            return _error("unknown_category")
        rate = DEMO_RATES_TO_USD[currency] / DEMO_RATES_TO_USD.get(campaign.currency, 1.0)
        import secrets
        donation_id = 900_000_000 + secrets.randbelow(99_999_999)  # demo ids, far from real Chuffed ones
        money = {"amount": amount, "currency": currency}
        label = dict(JobCategory.choices).get(category, "")
        # Exactly the shape Chuffed posts (dev-portal webhooks guide): one key, "data"; money in minor units.
        payload = {"data": {
            "id": donation_id,
            "created_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "donation": money, "total": money,
            "donation_converted": {"amount": round(amount * rate), "currency": campaign.currency},
            "recurring": False, "recurring_period": None, "recurring_iteration": 0,
            "payment_type": "stripe", "payment_vendor": {"name": "stripe", "reference": f"demo_{donation_id}"},
            "visibility": "visible",
            "recipient": {"type": "campaign", "id": campaign.chuffed_campaign_id},
            "campaign": {"id": campaign.chuffed_campaign_id, "title": campaign.title_en},
            "identity": {"email": d["email"], "first_name": d.get("first_name") or "", "last_name": "",
                         "address": None, "phone": None, "subscriptions": {"campaign": False}},
            "perk": {"title": label, "multiplier": 1, "answer": category} if category else None,
        }}
        raw = json.dumps(payload).encode()
        code, reason = chuffed.handle_webhook(raw, chuffed.signature(raw, settings.CHUFFED_WEBHOOK_SECRET),
                                              source=DonationSource.DEMO, actor=request.user)
        if code != 200:
            return Response({"detail": f"رفض المعالج المحاكاة ({reason})."}, status=400)
        donation = Donation.objects.select_related("donor", "campaign").get(chuffed_donation_id=str(donation_id))
        return Response(donation_json(donation), status=status.HTTP_201_CREATED)
