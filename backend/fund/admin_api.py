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
from fund import chuffed, mailer, services
from fund.models import (
    FEE_ACCOUNT, ProgrammeWeek, ShortfallAlert, WeeklyCheck, WeekStatus, Campaign, CampaignKind, CampaignStatus, CategorySource, Donation, DonationSource, EntryKind,
    OutboxEmail, OutboxStatus, PoolEntry, TransferBatch,
)
from django.utils import timezone

from jobs import categories
from programmes import ledger as L
from programmes import payout
from yawmiyati.money import ar_date, format_money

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
    "wallet_reference_required": "اكتب رقم التحويل إلى المحفظة.",
    "duplicate_wallet_reference": "رقم التحويل هذا مسجّل لتبرع مباشر من قبل.",
    "future_date": "تاريخ الوصول لا يكون في المستقبل.",
    "bad_fee": "الرسوم أغورات، من صفر إلى أقل من المبلغ.",
    "category_without_programme": "اختر فئة لها برنامج صندوق، أو اتركها للمتبرّع.",
    "original_amount_and_currency": "المبلغ الأصلي وعملته معًا (رمز من ثلاثة أحرف)، أو اتركهما.",
    "not_direct": "يُلغى بقيد عكسي التبرع المباشر فقط.",
    "reversed": "أُلغي هذا التبرع بقيد عكسي.",
    "reason_required": "اكتب سبب الإلغاء.",
    "already_used": "استُعمل من هذا التبرع شيء في الأجور، فلا يُلغى.",
    "pool_below_zero": "المال محجوز لبرامج هذا الأسبوع، فلا يُلغى الآن.",
    "bad_crypto_transaction_id": "رقم المعاملة المشفّرة أطول من ١٢٨ حرفًا.",
    "bad_crypto_asset": "اكتب رمز العملة المشفّرة بالحروف الإنجليزية، مثل USDT (١٠ أحرف على الأكثر).",
    "bad_crypto_amount": "اكتب المبلغ المشفّر رقمًا موجبًا كما في التحويل، مثل 1250.5.",
    "bad_broker_rate": "سعر الصرّاف أغورات لكل وحدة من عملة الحملة، أكبر من صفر.",
    "bad_broker_fee": "رسوم الصرّاف أغورات، من صفر فأكثر.",
    "bad_broker_receipt_reference": "رقم إيصال الصرّاف أطول من ١٠٠ حرف.",
}
# Demo only: rough rates to the campaign currency for simulated donations (Chuffed sends the real converted amount).
DEMO_RATES_TO_USD = {"USD": 1.0, "GBP": 1.27, "EUR": 1.08, "AUD": 0.66, "CAD": 0.73, "ILS": 0.27}


class FundAdminView(APIView):
    """Admin only. Every call first runs what is due lazily: a weekly check whose time has passed, settlements,
    and the category fallback (there is no cron on the free service)."""
    permission_classes = [IsAdminRole]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        from fund import weekly
        weekly.lazy()


def _error(code, http=status.HTTP_400_BAD_REQUEST):
    return Response({"error": code, "detail": ERRORS.get(code, code)}, status=http)


def ils(agorot):
    return {"amount": agorot, "display": format_money(agorot)}


def foreign(amount, currency):
    return {"amount": amount, "currency": currency, "display": services.minor_display(amount, currency)}


def category_label(code):
    return categories.label(code) if code else ""


def campaign_json(c, raised=None, count=None):
    return {"id": c.pk, "title_ar": c.title_ar, "title_en": c.title_en, "kind": c.kind,
            "kind_display": c.get_kind_display(), "status": c.status, "status_display": c.get_status_display(),
            "chuffed_url": c.chuffed_url, "chuffed_campaign_id": c.chuffed_campaign_id, "currency": c.currency,
            "display_target": foreign(c.display_target, c.currency),
            "start_date": c.start_date.isoformat() if c.start_date else None,
            "end_date": c.end_date.isoformat() if c.end_date else None,
            "donations_count": count or 0, "raised": foreign(raised or 0, c.currency)}


def donation_json(d, uses=None):
    """uses: fund.attribution's (when given, "can_reverse" says whether a direct donation can still be reversed).
    A direct donation has no campaign: campaign_id 0 and «تبرع مباشر» (the 1.1.0 app requires both)."""
    used = (uses.get(d.pk).used if uses and uses.get(d.pk) else 0) if uses is not None else None
    return {"id": d.pk, "campaign_id": d.campaign_id or 0,
            "campaign": d.campaign.title_ar if d.campaign else "تبرع مباشر",
            "chuffed_donation_id": d.chuffed_donation_id, "source": d.source, "source_display": d.get_source_display(),
            "direct": d.is_direct, "wallet_reference": d.transfer.bank_reference if d.is_direct and d.transfer else "",
            "fee": ils(d.direct_fee) if d.is_direct else None,
            "recorded_by": (d.transfer.recorded_by.phone if d.is_direct and d.transfer and d.transfer.recorded_by
                            else None),
            "reversed": d.reversed_at is not None,
            "reversed_at": d.reversed_at.isoformat() if d.reversed_at else None, "reversal_reason": d.reversal_reason,
            "used": ils(used) if used is not None else None,
            "can_reverse": bool(d.is_direct and not d.reversed_at and used == 0) if used is not None else None,
            "amount": foreign(d.amount, d.currency),
            "converted": (foreign(d.converted_amount, d.campaign.currency)
                          if d.converted_amount is not None and d.campaign else None),
            "donated_at": d.donated_at.isoformat(),
            "donor": {"email": d.donor.email, "first_name": d.donor.first_name, "language": d.donor.language},
            "category": d.category, "category_display": category_label(d.category),
            "category_source": d.category_source,
            "state": d.state, "transfer_id": d.transfer_id,
            "ils_received": ils(d.ils_received) if d.ils_received is not None else None,
            "has_reference": bool(d.reference_hash),
            "reference_issued_at": d.reference_issued_at.isoformat() if d.reference_issued_at else None}


def transfer_json(t):
    """The crypto route fields are optional for the apps (empty text or null when not recorded); "currency" is the
    campaign currency of its donations, when they share one (the unit of the broker's rate)."""
    rows = list(t.donations.values_list("pk", "campaign__currency"))
    ids = [pk for pk, _ in rows]
    currencies = {c for _, c in rows if c}
    return {"id": t.pk, "received_on": t.received_on.isoformat(), "ils_received": ils(t.ils_received),
            "bank_reference": t.bank_reference, "donations_count": len(ids), "donation_ids": ids,
            "created_at": t.created_at.isoformat(), "direct": t.direct,
            "currency": currencies.pop() if len(currencies) == 1 else "",
            "crypto_transaction_id": t.crypto_transaction_id, "crypto_asset": t.crypto_asset,
            "crypto_amount": t.crypto_amount,
            "broker_rate": ils(t.broker_rate_agorot) if t.broker_rate_agorot is not None else None,
            "broker_fee": ils(t.broker_fee_agorot) if t.broker_fee_agorot is not None else None,
            "broker_receipt_reference": t.broker_receipt_reference}


def entry_json(e):
    return {"id": e.pk, "kind": e.kind, "kind_display": EntryKind(e.kind).label, "amount": ils(e.amount),
            "donation_id": e.donation_id, "programme_id": e.programme_id,
            "programme": e.programme.name if e.programme_id else None,
            "week_start": e.programme_week.week_start.isoformat() if e.programme_week_id else None,
            "note": e.note, "created_at": e.created_at.isoformat()}


def _fund():
    from programmes.models import Institution, InstitutionKind
    return Institution.objects.filter(kind=InstitutionKind.WATHB_FUND).order_by("pk").first()


# ── campaigns ───────────────────────────────────────────────────────────────────

class CampaignListView(FundAdminView):
    """GET/POST campaigns/ — {"title_ar", "title_en", "kind", "currency", "display_target"?, "chuffed_url"?,
    "chuffed_campaign_id"?, "start_date"?, "end_date"?}."""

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


class CampaignStatusView(FundAdminView):
    """POST campaigns/<id>/status/ {"status": DRAFT | LIVE | CLOSED}."""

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

class DonationListView(FundAdminView):
    """GET donations/?campaign=&category=&state=in_transit|received|unassigned"""

    def get(self, request):
        from fund import attribution
        services.apply_fallbacks()
        rows = Donation.objects.select_related("donor", "campaign", "transfer__recorded_by")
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
            rows = rows.filter(transfer__isnull=False, category="", reversed_at__isnull=True)
        if q.get("source") in DonationSource.values:
            rows = rows.filter(source=q["source"])
        uses = attribution.load()[0]
        return Response([donation_json(d, uses) for d in rows[:500]])


class DonationCategoryView(FundAdminView):
    """POST donations/<id>/category/ {"category"} — set by the admin (source ADMIN)."""

    def post(self, request, pk):
        donation = Donation.objects.select_related("donor", "campaign").filter(pk=pk).first()
        if donation is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            services.set_category(donation, request.data.get("category") or "", CategorySource.ADMIN, request.user)
        except services.FundError as exc:
            return _error(str(exc), status.HTTP_409_CONFLICT if str(exc) == "already_in_pool" else 400)
        return Response(donation_json(donation))


class DonationNewReferenceView(FundAdminView):
    """POST donations/<id>/new-reference/ — a new code, emailed through the outbox; the old one stops working."""

    def post(self, request, pk):
        donation = Donation.objects.select_related("donor", "campaign").filter(pk=pk).first()
        if donation is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        if donation.reversed_at:
            return _error("reversed")
        services.issue_reference(donation, request.user, kind="reference_renewed")
        email = donation.emails.order_by("-pk").first()
        return Response({**donation_json(donation), "outbox_email_id": email.pk if email else None})


class DirectDonationView(FundAdminView):
    """GET donations/direct/ — the categories a direct donation can go to (those with a fund programme).
    POST donations/direct/ {"ils_received" (agorot), "received_on", "email", "first_name"?, "category"?,
    "wallet_reference", "original_amount" (minor units)? + "original_currency"?, "fee" (agorot, default 0)} —
    money that reached the fund's wallet without Chuffed: received at once, thanked with a reference code."""

    def get(self, request):
        from fund import donor as D
        return Response({"categories": [{"value": c, "label": category_label(c)} for c in D.choosable_categories()]})

    def post(self, request):
        d = request.data
        try:
            received_on = datetime.date.fromisoformat(str(d.get("received_on") or ""))
        except ValueError:
            return Response({"detail": "تاريخ الوصول بصيغة YYYY-MM-DD."}, status=400)
        try:
            donation = services.record_direct(
                ils_received=d.get("ils_received"), received_on=received_on, email=d.get("email") or "",
                first_name=d.get("first_name") or "", category=d.get("category") or "",
                wallet_reference=d.get("wallet_reference") or "", original_amount=d.get("original_amount"),
                original_currency=d.get("original_currency") or "", fee=d.get("fee", 0), actor=request.user)
        except services.FundError as exc:
            return _error(str(exc))
        from fund import attribution
        return Response(donation_json(donation, attribution.load()[0]), status=status.HTTP_201_CREATED)


class DonationReverseView(FundAdminView):
    """POST donations/<id>/reverse/ {"reason"} — a direct donation recorded by mistake, before use: reversing
    entries, never a deletion."""

    def post(self, request, pk):
        donation = Donation.objects.filter(pk=pk).first()
        if donation is None:
            return Response(NOT_FOUND, status=status.HTTP_404_NOT_FOUND)
        try:
            donation = services.reverse_direct(donation, request.data.get("reason") or "", request.user)
        except services.FundError as exc:
            return _error(str(exc), status.HTTP_409_CONFLICT if str(exc) in ("already_used", "pool_below_zero") else 400)
        from fund import attribution
        donation = Donation.objects.select_related("donor", "campaign", "transfer__recorded_by").get(pk=donation.pk)
        return Response(donation_json(donation, attribution.load()[0]))


class DonationImportView(FundAdminView):
    """POST donations/import/ (multipart: file, campaign) — Chuffed's «Donation Data» CSV; idempotent on ID."""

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

class TransferListView(FundAdminView):
    """GET/POST transfers/ — {"received_on", "ils_received" (agorot, net: what reached the fund's wallet),
    "bank_reference", and "donation_ids": [...] or "all_in_transit": true (every donation received by Chuffed and not
    yet transferred)}. Optional, the crypto route: "crypto_transaction_id", "crypto_asset" (USDT), "crypto_amount"
    (text, as stated), "broker_rate_agorot" (per 1 unit of the campaign currency), "broker_fee_agorot",
    "broker_receipt_reference"."""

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
                                             donations.order_by("pk"), request.user,
                                             route={k: d.get(k) for k in services.ROUTE_FIELDS})
        except services.FundError as exc:
            return _error(str(exc))
        return Response(transfer_json(batch), status=status.HTTP_201_CREATED)


# ── pools, outbox, settings ─────────────────────────────────────────────────────

class PoolsView(FundAdminView):
    """GET pools/ — balance per category with its entries, the unassigned balance, the in-transit total, the fees."""

    def get(self, request):
        services.apply_fallbacks()
        result = []
        for code, label in categories.labels().items():
            entries = list(PoolEntry.objects.filter(account=code).select_related("programme", "programme_week")[:200])
            bal = services.balance(code)
            if entries or bal:
                result.append({"category": code, "label": label, "balance": ils(bal),
                               "entries": [entry_json(e) for e in entries]})
        transit = services.in_transit()
        return Response({
            "categories": result,
            "unassigned": ils(services.unassigned_total()),
            "unassigned_count": Donation.objects.filter(transfer__isnull=False, category="", reversed_at__isnull=True).count(),
            "in_transit": {"count": transit["count"],
                           "by_currency": [foreign(v, k) for k, v in sorted(transit["by_currency"].items())]},
            "fees": ils(services.balance(FEE_ACCOUNT)),
            "fee_percent": services.fund_settings().fee_percent,
            "shortfalls": [{"id": a.pk, "programme": a.programme_week.programme.name,
                            "week_start": a.programme_week.week_start.isoformat(), "amount": ils(a.amount)}
                           for a in ShortfallAlert.objects.filter(resolved_at__isnull=True)
                           .select_related("programme_week__programme")],
        })


def outbox_json(e):
    return {"id": e.pk, "to_email": e.to_email, "subject": e.subject, "body": e.body, "kind": e.kind,
            "donation_id": e.donation_id, "created_at": e.created_at.isoformat(), "status": e.status,
            "status_display": e.get_status_display(), "attempts": e.attempts,
            "sent_at": e.sent_at.isoformat() if e.sent_at else None, "last_error": e.last_error,
            "can_resend": e.status == OutboxStatus.FAILED and e.last_error != mailer.SUPERSEDED}


class OutboxView(FundAdminView):
    """GET outbox/ — every email the fund sends, with its status (a list, as the 1.1.0 app reads it)."""

    def get(self, request):
        return Response([outbox_json(e) for e in OutboxEmail.objects.all()[:200]])


class OutboxSendingView(FundAdminView):
    """GET outbox/sending/ — whether anything leaves now, and if not why (an Arabic sentence naming the variables)."""

    def get(self, request):
        return Response({"sending": mailer.problem() is None, "problem": mailer.problem() or ""})


class OutboxResendView(FundAdminView):
    """POST outbox/<id>/resend/ — «إرسال مرة أخرى» for a failed email: five new attempts, the first one now."""

    def post(self, request, pk):
        email = OutboxEmail.objects.filter(pk=pk).first()
        if email is None:
            return Response(NOT_FOUND, status=404)
        if not outbox_json(email)["can_resend"]:
            return Response({"detail": "تُعاد فقط رسالة تعذّر إرسالها."}, status=400)
        try:
            email = mailer.resend(email)
        except mailer.NotConfigured as exc:
            return Response({"detail": str(exc)}, status=400)
        services.audit(request.user, "fund_email_resent", "OutboxEmail", email.pk, status=email.status)
        return Response(outbox_json(email))


class OutboxTestView(FundAdminView):
    """POST outbox/test/ {"to"} — «رسالة تجريبية»: a short email to the admin's address; the provider's answer in
    plain Arabic. The address is not stored or logged."""

    def post(self, request):
        from django.core.exceptions import ValidationError
        from django.core.validators import validate_email
        to = str(request.data.get("to") or "").strip()
        try:
            validate_email(to)
        except ValidationError:
            return Response({"detail": "اكتب عنوان بريد صحيحًا."}, status=400)
        ok, message, answer = mailer.send_test(to)
        services.audit(request.user, "fund_test_email", "OutboxEmail", "", ok=ok)
        return Response({"ok": ok, "message": message, "provider_answer": answer})


class FundSettingsView(FundAdminView):
    """GET/PATCH settings/ {"fee_percent" (0–50), "fallback_hours" (1–168), "estimated_rate_agorot" (0–100000)}."""
    FIELDS = (("fee_percent", 0, 50), ("fallback_hours", 1, 168), ("estimated_rate_agorot", 0, 100_000))

    @classmethod
    def values(cls, s):
        return {field: getattr(s, field) for field, _, _ in cls.FIELDS}

    def get(self, request):
        s = services.fund_settings()
        return Response({**self.values(s), "check_weekday": s.check_weekday,
                         "check_time": s.check_time.strftime("%H:%M"), "priority_after_checks": s.priority_after_checks})

    def patch(self, request):
        s = services.fund_settings()
        before = self.values(s)
        for field, low, high in self.FIELDS:
            if field in request.data:
                value = request.data[field]
                if not isinstance(value, int) or isinstance(value, bool) or not low <= value <= high:
                    return Response({"detail": f"{field} من {low} إلى {high}."}, status=400)
                setattr(s, field, value)
        s.save()
        after = self.values(s)
        services.audit(request.user, "fund_settings_changed", "FundSettings", s.pk, before=before, after=after)
        return Response({**after, "check_weekday": s.check_weekday, "check_time": s.check_time.strftime("%H:%M"),
                         "priority_after_checks": s.priority_after_checks})


# ── demo ────────────────────────────────────────────────────────────────────────

class DemoSimulateDonationView(FundAdminView):
    """POST demo/simulate-donation/ {"email", "first_name", "amount" (minor units), "currency", "category"?} —
    demo service only (DEMO_MODE): a signed payload posted through the real webhook handler."""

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
        if category and not categories.choosable(category):
            return _error("unknown_category")
        rate = DEMO_RATES_TO_USD[currency] / DEMO_RATES_TO_USD.get(campaign.currency, 1.0)
        import secrets
        donation_id = 900_000_000 + secrets.randbelow(99_999_999)  # demo ids, far from real Chuffed ones
        money = {"amount": amount, "currency": currency}
        label = categories.label(category) if category else ""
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


# ── the weekly check (fund.weekly) ──────────────────────────────────────────────

def check_json(c):
    return {"id": c.pk, "target_week": c.target_week.isoformat(), "trigger": c.trigger,
            "trigger_display": c.get_trigger_display(), "run_at": c.run_at.isoformat(),
            "categories": [{**cat, "category_display": category_label(cat["category"]),
                            "balance_before": ils(cat["balance_before"]), "reserved": ils(cat["reserved"]),
                            "balance_after": ils(cat["balance_after"]),
                            "waiting": [{**w, "quorum": ils(w["quorum"])} for w in cat["waiting"]]}
                           for cat in c.log.get("categories", [])]}


class CheckPreviewView(FundAdminView):
    """GET check/preview/ — per category: the balance, the waiting programmes (quorum, checks waited, coverage =
    balance ÷ quorum), the set that would be activated now, and the balance after."""

    def get(self, request):
        from fund import weekly
        p = weekly.preview()
        for cat in p["categories"]:
            cat["category_display"] = category_label(cat["category"])
            cat["balance"], cat["would_reserve"], cat["balance_after"] = (
                ils(cat["balance"]), ils(cat["would_reserve"]), ils(cat["balance_after"]))
            for w in cat["waiting"]:
                w["quorum"] = ils(w["quorum"])
        return Response({**p, "demo_mode": bool(getattr(settings, "DEMO_MODE", False))})


class CheckHistoryView(FundAdminView):
    """GET check/history/ — the checks, newest first, with their per-category log."""

    def get(self, request):
        return Response([check_json(c) for c in WeeklyCheck.objects.all()[:52]])


class CheckRunView(FundAdminView):
    """POST check/run/ — runs the check whose time has passed, if it has not run yet. Demo service only:
    {"week_start": "YYYY-MM-DD"} (a Saturday, past weeks allowed) runs it for that week at once."""

    def post(self, request):
        from fund import weekly
        from fund.models import CheckTrigger
        week = request.data.get("week_start")
        if week:
            if not getattr(settings, "DEMO_MODE", False):
                return Response({"detail": "اختيار الأسبوع متاح في الخدمة التجريبية فقط."}, status=403)
            try:
                target = datetime.date.fromisoformat(week)
            except ValueError:
                return Response({"detail": "الأسبوع بصيغة YYYY-MM-DD."}, status=400)
            if target.weekday() != 5:
                return Response({"detail": "الأسبوع يبدأ يوم سبت."}, status=400)
            trigger = CheckTrigger.DEMO
        else:
            target = weekly.due_check()
            if target is None:
                return Response({"detail": "لم يحن موعد الفحص، أو جرى لهذا الأسبوع."}, status=409)
            trigger = CheckTrigger.ADMIN
        check, created = weekly.run_check(target, trigger, actor=request.user)
        if not created:
            return Response({"detail": "جرى الفحص لهذا الأسبوع من قبل.", "check": check_json(check)}, status=409)
        return Response(check_json(check), status=status.HTTP_201_CREATED)


def fund_line_json(programme, line):
    return {"id": f"{line.programme_id}-{line.week:%Y%m%d}-{line.business_id}",
            "statement_line_id": line.frozen.pk if line.frozen else None, "business_id": line.business_id,
            "business": line.business_name, "verified_days": line.verified_days,
            "adjustment_days": line.adjustment_days, "amount_due": ils(line.amount_due), "status": line.status,
            "payment": {"amount": ils(line.payment.amount), "reference": line.payment.reference,
                        "recorded_at": line.payment.recorded_at.isoformat(),
                        "business_status": line.payment.business_status} if line.payment else None,
            "can_pay": False}  # FUND programmes are paid day by day (daily/)


def week_json(pw, ledger):
    from fund import daily, weekly
    from fund.models import DailyPayment
    end = pw.week_start + datetime.timedelta(days=6)
    due = daily.week_due(pw.programme, pw.week_start)
    paid = DailyPayment.objects.filter(programme=pw.programme, work_date__gte=pw.week_start,
                                       work_date__lte=end).aggregate(s=Sum("amount"))["s"] or 0
    from reserve import support
    paid += support.sent_between(pw.programme, pw.week_start, end)  # the support share of wages Wathb sent
    return {"id": pw.pk, "week_start": pw.week_start.isoformat(),
            "week_end": (pw.week_start + datetime.timedelta(days=6)).isoformat(), "status": pw.status,
            "status_display": pw.get_status_display(), "reserved": ils(pw.reserved),
            "held": ils(weekly.held(pw)), "due": ils(pw.final_due if pw.final_due is not None else due),
            "paid": ils(paid), "released": ils(pw.released or 0),
            "settles_on": (pw.week_start + datetime.timedelta(days=6 + weekly.SETTLE_AFTER_DAYS)).isoformat()}


class FundProgrammeView(FundAdminView):
    """GET programmes/<id>/ — a FUND programme: its quorum for the next target week with the numbers behind it,
    its state (تجميع / مفعّل للأسبوع … / تسوية) and its weeks (reserved, due, paid, released)."""

    def get(self, request, pk):
        from fund import weekly
        from programmes.models import FundingPath, Programme
        programme = Programme.objects.filter(pk=pk, funding_path=FundingPath.FUND).first()
        if programme is None:
            return Response(NOT_FOUND, status=404)
        today = timezone.localdate()
        target = weekly.next_saturday(today)
        amount, details = weekly.quorum(programme, target)
        weeks = list(ProgrammeWeek.objects.filter(programme=programme))
        current = next((w for w in weeks if w.status == WeekStatus.ACTIVE), None)
        if current and today <= current.week_start + datetime.timedelta(days=6):
            state, label = "ACTIVE", f"مفعّل للأسبوع الذي يبدأ {ar_date(current.week_start)}"
        elif current:
            state, label = "SETTLING", "تسوية"
        else:
            state, label = "COLLECTING", "تجميع"
        ledger = L.Ledger(programme)
        return Response({
            "programme_id": programme.pk, "state": state, "state_display": label,
            "target_week": target.isoformat(), "quorum": ils(amount),
            "quorum_details": {**details, "support_per_day": ils(details["support_per_day"])},
            "checks_waited": weekly.checks_waited(programme), "category_balance": ils(services.balance(programme.category)),
            "weeks": [week_json(w, ledger) for w in weeks]})


class FundWeekView(FundAdminView):
    """GET weeks/<id>/ — a programme week and its statement lines."""

    def get(self, request, pk):
        pw = ProgrammeWeek.objects.select_related("programme").filter(pk=pk).first()
        if pw is None:
            return Response(NOT_FOUND, status=404)
        ledger = L.Ledger(pw.programme)
        return Response({**week_json(pw, ledger), "programme_id": pw.programme_id, "programme": pw.programme.name,
                         "lines": [fund_line_json(pw.programme, l) for l in ledger.week_lines(pw.week_start)]})


class SettleNowView(FundAdminView):
    """POST weeks/<id>/settle-now/ — demo service only: settle the week at once."""

    def post(self, request, pk):
        if not getattr(settings, "DEMO_MODE", False):
            return Response({"detail": "متاح في الخدمة التجريبية فقط."}, status=403)
        from fund import weekly
        pw = ProgrammeWeek.objects.select_related("programme").filter(pk=pk).first()
        if pw is None:
            return Response(NOT_FOUND, status=404)
        weekly.settle(pw, request.user)
        return Response(week_json(pw, L.Ledger(pw.programme)))


# ── daily support payments (fund.daily) ─────────────────────────────────────────

def reminder_sms_json(message):
    """The worker's reminder SMS, when one was queued: its state and, once reported, its delivery."""
    if message is None:
        return None
    from sms.models import FAILED_DELIVERY
    if message.delivery_status:
        display = message.get_delivery_status_display()
    else:
        display = message.get_state_display()
    return {"state": message.state, "delivery_status": message.delivery_status, "display": f"الرسالة النصية: {display}",
            "failed": message.delivery_status in FAILED_DELIVERY}


def business_day_json(d, reminders=None):
    """reminders: daily.worker_sms() for the listed days (one query); looked up for this day when absent. Workers
    whose reminder SMS did not reach them come first: the admin calls them."""
    from fund import daily
    from yawmiyati.money import to_arabic_indic
    if reminders is None:
        reminders = daily.worker_sms([d])
    sms = {w.worker_id: reminder_sms_json(reminders.get((d.key, w.worker_id))) for w in d.workers}
    workers = sorted(d.workers, key=lambda w: not (sms[w.worker_id] or {}).get("failed"))
    wallet = d.business.support_wallet
    return {
        "key": d.key, "programme": {"id": d.programme.pk, "name": d.programme.name},
        "business": {"id": d.business.pk, "name": d.business.legal_name, "capacity": d.business.capacity},
        "date": d.date.isoformat(), "state": d.state,
        "state_display": {"READY": "جاهز للدفع", "PAID": "مدفوع", "HELD": "موقوف لشكوى",
                          "WAITING": f"ينتظر تأكيد {to_arabic_indic(len(d.blocking))} من "
                                     f"{to_arabic_indic(len(d.workers))}"}[d.state],
        "confirmed": d.confirmed, "counted": d.counted, "workers_total": len(d.workers),
        "rate": ils(d.rate), "amount": ils(d.amount),
        "wallet": {"number": wallet, "provider": d.business.support_wallet_provider} if wallet else None,
        "payment": {"id": d.payment.pk, "reference": d.payment.reference, "recorded_at": d.payment.recorded_at.isoformat(),
                    # the business's answer: confirmed receipt, «لم يصلني», or not yet
                    "business_status": d.payment.business_status,
                    "business_status_display": d.payment.get_business_status_display(),
                    "business_responded_at": d.payment.business_responded_at.isoformat()
                    if d.payment.business_responded_at else None,
                    # «تم الحل» for a «لم يصلني» (optional for the apps)
                    "admin_resolved_at": d.payment.admin_resolved_at.isoformat()
                    if d.payment.admin_resolved_at else None,
                    "admin_resolution_notes": d.payment.admin_resolution_notes}
        if d.payment else None,
        "blocked_reason": daily.blocked_reason(d),
        # who pays (optional for the apps): FUND, or WATHB («وَثْب يدفع عنكم», from the programme's own balance)
        "payer": "WATHB" if d.programme.payer == "WATHB" and d.programme.funding_path != "FUND" else "FUND",
        "workers": [{"assignment_id": str(w.assignment_id), "name": w.name, "status": w.status,
                     "status_display": daily.WORKER_LABELS[w.status],
                     "call": {"name": w.name, "phone": w.phone} if w.call else None,
                     "reminder_sms": sms[w.worker_id]} for w in workers],
    }


class DailyListView(FundAdminView):
    """GET daily/?from=YYYY-MM-DD&to=YYYY-MM-DD&programme=<id> — business-days grouped by date, newest first
    (default: the last 21 days). Admins only: workers' phones appear only where «اتصل بالعامل» is due."""

    def get(self, request):
        from fund import daily
        from programmes.models import FundingPath, Programme
        today = timezone.localdate()
        try:
            start = datetime.date.fromisoformat(request.query_params["from"]) if request.query_params.get("from") \
                else today - datetime.timedelta(days=21)
            end = datetime.date.fromisoformat(request.query_params["to"]) if request.query_params.get("to") else today
        except ValueError:
            return Response({"detail": "التاريخ بصيغة YYYY-MM-DD."}, status=400)
        programmes = Programme.objects.filter(payout.daily_paid_q())
        if request.query_params.get("programme", "").isdigit():
            programmes = programmes.filter(pk=request.query_params["programme"])
        groups = {}
        days = daily.business_days(programmes, start, end)
        reminders = daily.worker_sms(days)
        for d in days:
            groups.setdefault(d.date, []).append(business_day_json(d, reminders))
        return Response([{"date": day.isoformat(), "days": rows} for day, rows in sorted(groups.items(), reverse=True)])


DAILY_FILE_HEADER = ["key", "date", "programme", "business_id", "business", "confirmed_workers", "counted_workers",
                     "rate_ils", "amount_ils", "wallet", "wallet_provider", "note", "payer"]


class DailyReadyFileView(FundAdminView):
    """GET daily/ready.csv?from&to&programme — the business-days «جاهز للدفع», one line each, for paying from Wathb's
    wallet: support wallet and provider, the confirmed and counted workers (counts only) and the rate, so amount =
    counted × rate can be checked. No worker names or phones. Recording stays one reference per day (daily/pay/).
    The download is audited, never with the wallets."""

    def get(self, request):
        import io
        from django.http import HttpResponse
        from fund import daily
        from programmes.models import FundingPath, Programme
        from programmes.payout import shekels
        today = timezone.localdate()
        try:
            start = datetime.date.fromisoformat(request.query_params["from"]) if request.query_params.get("from") \
                else today - datetime.timedelta(days=21)
            end = datetime.date.fromisoformat(request.query_params["to"]) if request.query_params.get("to") else today
        except ValueError:
            return Response({"detail": "التاريخ بصيغة YYYY-MM-DD."}, status=400)
        programmes = Programme.objects.filter(payout.daily_paid_q())
        if request.query_params.get("programme", "").isdigit():
            programmes = programmes.filter(pk=request.query_params["programme"])
        days = [d for d in daily.business_days(programmes, start, end) if d.state == "READY"]
        from yawmiyati import csv_safe
        out = io.StringIO()
        rows = []
        for d in sorted(days, key=lambda d: (d.date, d.programme.pk, d.business.pk)):
            wallet = d.business.support_wallet
            note = "over_reserve" if daily.over_reserve(d) else ("" if wallet else "no_wallet")
            rows.append([d.key, d.date.isoformat(), d.programme.name, d.business.pk, d.business.legal_name,
                         d.confirmed, d.counted, shekels(d.rate), shekels(d.amount), wallet or "",
                         d.business.support_wallet_provider if wallet else "", note,
                         "wathb_pays" if payout.wathb_pays(d.programme) else "fund"])
        csv_safe.write(out, DAILY_FILE_HEADER, rows)
        services.audit(request.user, "fund_daily_file_downloaded", "DailyPayment", "", start=start.isoformat(),
                       end=end.isoformat(), rows=len(days))
        response = HttpResponse("\ufeff" + out.getvalue(), content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="wathb-fund-daily-{start}-{end}.csv"'
        return response


class DailyPayView(FundAdminView):
    """POST daily/pay/ {"programme", "business", "date", "reference"} — a READY business-day, paid from Wathb's
    wallet to the business's support wallet; the business is told."""

    def post(self, request):
        from accounts.models import BusinessProfile
        from fund import daily
        from programmes.models import FundingPath, Programme
        d = request.data
        programme = Programme.objects.filter(payout.daily_paid_q(), pk=d.get("programme")).first() \
            if str(d.get("programme", "")).isdigit() else None
        business = BusinessProfile.objects.filter(pk=d.get("business")).first() \
            if str(d.get("business", "")).isdigit() else None
        try:
            date = datetime.date.fromisoformat(d.get("date") or "")
        except ValueError:
            date = None
        if programme is None or business is None or date is None:
            return Response(NOT_FOUND, status=404)
        try:
            daily.record_payment(programme, business, date, d.get("reference") or "", request.user)
        except daily.DailyError as exc:
            messages = {"reference_required": "رقم التحويل مطلوب.", "no_day": "لا يوم عمل لهذه المنشأة في هذا التاريخ.",
                        "already_paid": "دُفع هذا اليوم من قبل.", "not_ready": "اليوم ليس جاهزًا للدفع بعد.",
                        "over_reserve": "يتجاوز رصيد البرنامج" if payout.wathb_pays(programme)
                        else "يتجاوز المبلغ المحجوز لهذا الأسبوع"}
            return Response({"error": str(exc), "detail": messages.get(str(exc), str(exc))},
                            status={"no_day": 404, "already_paid": 409}.get(str(exc), 400))
        return Response(business_day_json(daily.business_day(programme, business, date)), status=201)


class DailyResolveView(FundAdminView):
    """POST daily/payments/<id>/resolve/ {"notes"} — «تم الحل»: the admin closes a «لم يصلني» after talking to both
    sides. Audited; the payment itself does not change, and it no longer counts as open in the reconciliation."""

    def post(self, request, pk):
        from django.db import transaction
        from fund import daily
        from fund.models import DailyPayment
        from programmes.models import BusinessConfirmation
        from yawmiyati.request_ip import client_ip
        notes = str(request.data.get("notes") or "").strip()
        with transaction.atomic():
            payment = DailyPayment.objects.select_for_update().filter(
                pk=pk, business_status=BusinessConfirmation.NOT_RECEIVED).first()
            if payment is None:
                return Response(NOT_FOUND, status=404)
            if not notes:
                return Response({"error": "notes", "detail": "اكتب ملاحظات الحل."}, status=400)
            if payment.admin_resolved_at:
                return Response({"detail": "حُلّ هذا البند من قبل."}, status=409)
            payment.admin_resolved_at = timezone.now()
            payment.admin_resolution_notes = notes[:1000]
            payment.save(update_fields=["admin_resolved_at", "admin_resolution_notes"])
            services.audit(request.user, "daily_support_issue_resolved", "DailyPayment", payment.pk,
                           ip=client_ip(request), notes=notes[:200])
        return Response(business_day_json(daily.business_day(payment.programme, payment.business, payment.work_date)))


class DailyAbsentView(FundAdminView):
    """POST daily/absent/ {"assignment"} — the business says the worker did not come: not counted, does not block
    the day; the worker is told and may dispute."""

    def post(self, request):
        from assignments.models import Assignment
        from fund import daily
        task = Assignment.objects.select_related("job__programme", "job__business", "worker").filter(
            pk=request.data.get("assignment")).first() if request.data.get("assignment") else None
        if task is None:
            return Response(NOT_FOUND, status=404)
        try:
            daily.mark_absent(task, request.user)
        except daily.DailyError as exc:
            messages = {"not_fund": "هذه المهمة ليست في برنامج للصندوق.", "already_paid": "دُفع هذا اليوم من قبل.",
                        "already_absent": "سُجّل غيابه من قبل."}
            return Response({"error": str(exc), "detail": messages.get(str(exc), str(exc))}, status=400)
        day = daily.business_day(task.job.programme, task.job.business, task.job.work_date)
        return Response(business_day_json(day), status=201)
