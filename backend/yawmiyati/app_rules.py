"""Everything the apps show that is a business rule: status labels, sectors, wage bases, programme lists, the
deadlines and the sentences built from them. The iPhone app fetches it (GET /api/v1/app/rules/), keeps the last copy,
and shows the server's value over the one built into it: a change here reaches every installed app with no new build.
Pure design text stays in the apps."""
from jobs import categories
from jobs.models import WageBasis
from programmes.models import FundingPath, InstitutionKind, MemberRole, Payer, Stage

# The deadlines the apps mention (the server applies them where named).
AUTO_CONFIRM_HOURS = 24      # assignments.views._auto_confirm_pending: attendance and completion confirm themselves
NOT_RECEIVED_HOURS = 24      # wages: «لم أستلم أجري» after an automatic transfer, then it counts as received
UNPAID_ALERT_DAYS = 3        # wages.views.AdminUnpaidWageListView, notifications: unpaid wages to follow up
WATHB_RETURN_DAYS = 14       # programmes.wathb.RETURN_WITHIN: a cancelled «وَثْب يدفع عنكم» programme's money


def _ar(n):
    return str(n).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))


def _options(choices):
    return [{"value": v, "label": label} for v, label in choices]


LABELS = {
    "job": {"DRAFT": "مسودة", "PENDING_REVIEW": "قيد المراجعة", "PUBLISHED": "منشور", "FILLED": "اكتمل العدد",
            "IN_PROGRESS": "قيد التنفيذ", "COMPLETED": "منتهية", "CANCELLED": "ملغاة"},
    "application_worker": {"PENDING": "بانتظار رد المنشأة", "OFFERED": "معروض", "ACCEPTED": "مقبول",
                           "REJECTED": "مرفوض", "WITHDRAWN": "مسحوب", "EXPIRED": "انتهت المهلة", "CANCELLED": "ملغى"},
    "application_business": {"PENDING": "بانتظار ردّك", "OFFERED": "عُرض عليه", "ACCEPTED": "قبل", "REJECTED": "مرفوض",
                             "WITHDRAWN": "انسحب", "EXPIRED": "انتهت المهلة", "CANCELLED": "ملغى"},
    "assignment": {"OFFERED": "عرض جديد", "ACCEPTED": "مقبول", "DECLINED": "مرفوض", "ACTIVE": "نشط",
                   "COMPLETED": "مكتمل", "CANCELLED": "ملغى"},
    "wage_worker": {"PENDING": "معلق", "DUE": "مستحق", "DECLARED": "أُعلن الدفع", "AWAITING_ACK": "بانتظار تأكيدك",
                    "UNDER_REVIEW": "قيد المراجعة", "DISPUTED": "متنازع عليه", "VERIFIED_PAID": "مدفوع ومؤكد",
                    "REJECTED": "مرفوض", "CANCELLED": "ملغى"},
    "wage_business": {"PENDING": "معلق", "DUE": "مستحق", "DECLARED": "تم الإعلان", "AWAITING_ACK": "بانتظار التأكيد",
                      "UNDER_REVIEW": "قيد المراجعة", "DISPUTED": "متنازع عليه", "VERIFIED_PAID": "مدفوع ومؤكد",
                      "REJECTED": "مرفوض", "CANCELLED": "ملغى"},
    "attendance": {"SUBMITTED": "بانتظار التأكيد", "CONFIRMED": "مؤكَّد", "DISPUTED": "معترَض عليه", "CANCELLED": "ملغى"},
    "completion": {"SUBMITTED": "بانتظار التأكيد", "CONFIRMED": "مؤكَّد", "DISPUTED": "معترَض عليه"},
    "business_verification": {"PENDING": "في انتظار التحقق", "APPROVED": "موثّق ✓", "REJECTED": "مرفوض",
                              "SUSPENDED": "موقوف"},
    "verification_admin": {"PENDING": "معلق", "APPROVED": "موافق عليه", "REJECTED": "مرفوض", "SUSPENDED": "موقوف"},
    "dispute": {"OPEN": "مفتوح", "IN_REVIEW": "قيد المراجعة", "RESOLVED": "محلول", "CLOSED": "مغلق"},
    "programme_stage": dict(Stage.choices),  # the admin API's stage_display, the same words
    "terms": {"work_date": "يوم العمل", "start_time": "وقت البداية", "end_time": "وقت النهاية",
              "location_city": "المدينة", "location_address": "العنوان", "wage_amount": "الأجر",
              "wage_basis": "طريقة احتساب الأجر", "description": "الوصف", "required_skills": "المهارات المطلوبة",
              "attendance_requirements": "شروط الحضور", "cancellation_policy": "سياسة الإلغاء",
              "additional_conditions": "شروط إضافية"},
    "wage_basis_word": {"PER_DAY": "يومي", "PER_HOUR": "بالساعة", "PER_TASK": "بالمهمة"},
    "wage_basis_unit": {"PER_DAY": "/ يوم", "PER_HOUR": "/ ساعة", "PER_TASK": "/ مهمة"},
    "payment_method": {"JAWWAL_PAY": "جوال باي", "PALPAY": "بال باي", "BANK_OF_PALESTINE": "بنك فلسطين"},
}


def _job_payment_footnote():
    from reserve import weeks
    if weeks.enabled():  # one sentence true for both: before publishing the server says which one this is
        return ("يدفع صاحب العمل الأجر عبر Jawwal Pay يوم العمل نفسه، إلا في فرصة مدعومة بالرصيد المحجوز فيدفعه وَثْب "
                "كاملًا. نخبرك قبل النشر إن لم تكن الفرصة مدعومة.")
    return "يُدفع الأجر عبر Jawwal Pay يوم العمل نفسه."


def rules():
    labels = dict(LABELS)
    labels["category"] = categories.labels()  # every category, stopped ones too: old records still show theirs
    out = _rules(labels)
    from django.conf import settings
    if settings.PLACEMENTS_ENABLED:  # docs/PLACEMENTS.md: the key exists only while on, so older apps never see it
        out["placements"] = _placements()
    return out


def _placements():
    """What a placement programme reads (section 5) and the qualification lists (section 7), so the apps never
    hardcode 3 days or a month. Per-programme values come with the programme itself (admin API programme_json)."""
    from placements.models import TECHNICAL_REASONS, EducationLevel, ExcuseKind, ExtensionReason, ExtensionStatus, PeriodPayStatus
    from placements.services import TRUST_LABELS, speciality_options
    from programmes.models import PayPeriod, ProgrammeKind
    return {
        "lists": {"programme_kind": _options(ProgrammeKind.choices), "pay_period": _options(PayPeriod.choices),
                  "education_level": _options(EducationLevel.choices), "speciality": speciality_options(),
                  "trust_level": [{"value": k, "label": v} for k, v in TRUST_LABELS.items()],
                  "excuse_kind": _options(ExcuseKind.choices), "period_pay_status": _options(PeriodPayStatus.choices),
                  "extension_reason": [{"value": k, "label": v, "technical": k in TECHNICAL_REASONS} for k, v in ExtensionReason.choices],
                  "extension_status": _options(ExtensionStatus.choices)},
        "defaults": {"pay_period": PayPeriod.MONTH, "pay_grace_days": 3, "absence_threshold_days": 3,
                     "daily_hours_cap": 8, "weekly_hours_cap": 45, "retention_months": 3, "max_extension_days": 14},
        "texts": {"placement_programme": "برنامج تشغيل ممتد", "placement": "فرصة عمل ممتدة", "day": "يوم عمل",
                  "recorded": "مسجَّل", "verified": "موثّق", "pay_period": "فترة الدفع", "grace": "مهلة الدفع",
                  "host": "الجهة المستضيفة", "absent": "غائب", "excused": "غائب بعذر",
                  "period_pay": "أجر الفترة", "confirm_period": "أكّد استلام أجر الفترة", "report_period": "أبلغ عن مشكلة في الأجر",
                  "extension": "طلب تمديد موعد الدفع"},
    }


def _rules(labels):
    return {
        "version": 1,
        "labels": labels,
        "lists": {
            "category": categories.options(),  # active only: the choices for anything new
            "wage_basis": [{"value": v, "label": LABELS["wage_basis_word"][v]} for v in
                           (WageBasis.PER_DAY, WageBasis.PER_HOUR, WageBasis.PER_TASK)],
            "institution_kind": _options(InstitutionKind.choices),
            "member_role": _options(MemberRole.choices),
            "funding_path": _options(FundingPath.choices),
            "payer": _options(Payer.choices),
        },
        "limits": {"auto_confirm_hours": AUTO_CONFIRM_HOURS, "not_received_hours": NOT_RECEIVED_HOURS,
                   "unpaid_alert_days": UNPAID_ALERT_DAYS, "wathb_return_days": WATHB_RETURN_DAYS},
        "texts": texts(),
    }


def texts():
    h, d = f"{_ar(AUTO_CONFIRM_HOURS)} ساعة", _ar(UNPAID_ALERT_DAYS)
    nr = f"{_ar(NOT_RECEIVED_HOURS)} ساعة"
    return {
        "completion_submitted_business": f"أتمّ العامل يوم العمل ويطلب أجره. إن لم ترد خلال {h} يتأكد الإتمام تلقائيًا.",
        "completion_request_worker": (f"سيصل طلب أجرك إلى صاحب العمل الآن. إن لم يرد خلال {h} يتأكد إتمام العمل "
                                      "تلقائيًا ويصبح أجرك مستحقًا."),
        "completion_sent_worker": f"✓ أرسلت طلب أجرك. بانتظار صاحب العمل، ويتأكد تلقائيًا بعد {h} إن لم يرد.",
        "completion_how_worker": (f"عند انتهاء الشغل اضغط «أتممت يوم عملي واطلب أجري». يؤكد صاحب العمل، وإن لم يرد "
                                  f"خلال {h} يتأكد تلقائيًا."),
        "wage_received_worker": (f"وصلك أجرك عبر Jawwal Pay. إن لم يصلك اضغط «لم أستلم أجري» خلال {nr}، وبعدها "
                                 "يُعتبر مستلمًا."),
        "wage_sent_business": f"أبلغنا العامل. إن لم يصله الأجر يمكنه الاعتراض خلال {nr}.",
        "unpaid_header_admin": f"أجور لم تُدفع منذ {d} أيام",
        "wathb_cancel_admin": (f"لا تُدعم أي فرصة عمل فيه، ويُعاد كل ما وصل خلال {_ar(WATHB_RETURN_DAYS)} يومًا من "
                               "اليوم."),
        "programme_cancel_admin": ("لا تُدعم أي فرصة عمل فيه، وتنتهي مشاركة منشآته اليوم، ولا يدخل فحص الصندوق ولا "
                                   "خيارات المتبرعين."),
        "job_payment_footnote": _job_payment_footnote(),
    }
