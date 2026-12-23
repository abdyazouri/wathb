"""The sample programme for institutions (demo service only, yawmiyati.settings.demo): a finished «وَثْب يدفع عنكم»
programme as an institution's own would look, opened from «البداية» (ORG_SAMPLE_URL). seed_org_demo's build() calls
seed() at its very end, so everything already in the demo keeps its numbers. Never on the production database.

All fictional and is_test, every date fixed and in the past:
- «مؤسسة تجريبية», «برنامج التشغيل التجريبي», Gaza, Sat 21 Nov to Fri 18 Dec 2026; wage 40 ₪, support 20 ₪ (cap 20 ₪),
  budget 10,000 ₪; Wathb pays, open to every verified worker, 6 operating days, MoU signed.
- Money: 10,000 ₪ in on 19 Nov (funded that day), 400 ₪ returned on 22 Dec.
- Ten new businesses of capacity 2; 240 new workers with 2 days each, on two dates at two businesses.
- 24 work days (Saturday to Thursday), 2 workers per business a day: 480 days, 474 confirmed by the worker, 4 by the
  Wathb team's call, 2 by a dispute resolved for the worker, spread over the weeks and businesses.
- 240 daily payments of 40 ₪ (one per business-day), each confirmed by its business, each with its own dates.
So the pages show 474 verified days and 6 with other proof, 240 workers, 10 of 10 businesses, wages 19,200 ₪,
support due and paid 9,600 ₪, 96% of the budget, and nothing that needs attention.
- Two MANAGER members, one Arabic and one English, with unusable passwords (the sample is entered without one).
"""
import datetime
import random

INSTITUTION = "مؤسسة تجريبية"
PROGRAMME = "برنامج التشغيل التجريبي"
START = datetime.date(2026, 11, 21)  # a Saturday
END = datetime.date(2026, 12, 18)  # a Friday
FUNDED = datetime.date(2026, 11, 19)
RETURNED = datetime.date(2026, 12, 22)
WAGE, SUPPORT, BUDGET, RETURN = 4000, 2000, 1_000_000, 40_000  # agorot
BUSINESSES = [  # (name, category)
    ("ورشة السنديان للبناء", "CONSTRUCTION"), ("ورشة الميناء للحدادة", "CONSTRUCTION"),
    ("ورشة النور للدهان", "CONSTRUCTION"), ("مخزن الساحل", "LOADING"), ("معمل النخيل للأغذية", "FOOD"),
    ("مطبخ البيت", "FOOD"), ("محل الواحة للتموين", "RETAIL"), ("محل المنارة للأدوات", "RETAIL"),
    ("مشتل الربيع", "AGRICULTURE"), ("مغسلة الغيمة", "CLEANING"),
]
BUSINESS_PHONE = "05900610{:02d}"
WORKER_PHONE = "0590070{:03d}"
WORKERS = 240
PER_DAY = 2  # workers per business a day (its capacity)
WORK_DATES = [START + datetime.timedelta(days=7 * week + d) for week in range(4) for d in range(6)]  # Sat–Thu
# (work-date index, business index) → proof of one of its two days; every other day is WORKER_ACK.
OTHER_PROOFS = {(2, 1): "ADMIN_PHONE", (8, 4): "ADMIN_PHONE", (14, 6): "ADMIN_PHONE", (20, 9): "ADMIN_PHONE",
                (5, 3): "DISPUTE_RESOLVED", (17, 7): "DISPUTE_RESOLVED"}
MEMBERS = (("ar", "مديرة البرنامج (مثال)", "sample-ar@wathb.invalid"),
           ("en", "Programme manager (sample)", "sample-en@wathb.invalid"))


def plan():
    """[(work-date index, business index, worker index)]: the first 12 dates hold each worker's first day, the last 12
    their second, a day at the next business, so no worker works twice on a date or twice at one business."""
    out = []
    half = len(WORK_DATES) // 2
    slots = len(BUSINESSES) * PER_DAY
    for w in range(WORKERS):
        day, business = w // slots, (w % slots) // PER_DAY
        out.append((day, business, w))
        out.append((half + day, (business + 1) % len(BUSINESSES), w))
    return sorted(out)


def seed(actor):
    """Creates the sample; returns the programme. actor: who records the money and the payments (the demo admin)."""
    from accounts.models import BusinessProfile, Role, User, WorkerProfile
    from accounts.utils import normalize_phone
    from fund.models import DailyPayment
    from programmes import services
    from programmes.management.commands.seed_org_demo import ACK, at, make_day
    from programmes.models import BusinessConfirmation, InstitutionKind, MemberRole, MoneyKind, ProgrammeMoney

    random.seed(20261121)  # the pseudonyms come out the same on every build
    institution = services.create_institution(name=INSTITUTION, kind=InstitutionKind.ASSOCIATION,
                                              notes="بيانات عرض وهمية")
    programme = services.create_programme(
        institution=institution, name=PROGRAMME, donor="", region="غزة", start_date=START, end_date=END,
        reference_daily_wage=WAGE, support_per_day=SUPPORT, support_cap_per_day=SUPPORT, support_budget=BUDGET,
        weekly_days_cap_per_business=None, operating_days_per_week=6,
        share_payment_method="يدفع وَثْب عنكم يوميًا من رصيد البرنامج", mou_signed=True, data_sharing_signed=False,
        eligibility="OPEN", payer="WATHB", actor=actor)
    for lang, name, email in MEMBERS:
        services.create_member(institution=institution, name=name, email=email, role=MemberRole.MANAGER,
                               language=lang)  # the password stays unusable

    incoming = ProgrammeMoney.objects.create(programme=programme, kind=MoneyKind.INCOMING, amount=BUDGET,
                                             on_date=FUNDED, reference="SAMPLE-IN-1119", recorded_by=actor,
                                             note="تحويل المؤسسة (مثال)")
    ProgrammeMoney.objects.filter(pk=incoming.pk).update(recorded_at=at(FUNDED, 11))
    programme.wathb_funded_on = FUNDED
    programme.save(update_fields=["wathb_funded_on"])

    businesses = []
    for i, (name, category) in enumerate(BUSINESSES):
        phone = normalize_phone(BUSINESS_PHONE.format(i + 1))
        user = User.objects.create_user(phone, None, role=Role.BUSINESS, is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        profile = BusinessProfile.objects.create(
            user=user, is_test=True, legal_name=name, trade_name=name, location_city="غزة", location_address="غزة",
            contact_name=name, contact_phone=phone, verification_status="APPROVED", category=category,
            capacity=PER_DAY)
        services.add_business(programme, profile, START)
        businesses.append(profile)
    workers = []
    for i in range(WORKERS):
        user = User.objects.create_user(normalize_phone(WORKER_PHONE.format(i)), None, role=Role.WORKER,
                                        is_verified=True)
        user.set_unusable_password()
        user.save(update_fields=["password"])
        WorkerProfile.objects.create(user=user, is_test=True, full_name=f"عامل مثال {i + 1}", location_city="غزة")
        workers.append(user)

    seen = set()
    for n, (d, b, w) in enumerate(plan()):
        first = (d, b) not in seen  # a business-day's first worker carries its other proof, if any
        seen.add((d, b))
        state = OTHER_PROOFS.get((d, b), ACK) if first else ACK
        make_day(programme, businesses[b], BUSINESSES[b][1], workers[w], WORK_DATES[d], state, n,
                 wage=WAGE, reference=f"JP-SAMPLE-{n:05d}")

    for d, day in enumerate(WORK_DATES):
        for b, business in enumerate(businesses):
            payment = DailyPayment.objects.create(
                programme=programme, business=business, work_date=day, confirmed_workers=PER_DAY, rate=SUPPORT,
                amount=PER_DAY * SUPPORT, reference=f"TRF-SAMPLE-{day:%m%d}-{b + 1:02d}", recorded_by=actor,
                business_status=BusinessConfirmation.CONFIRMED, business_responded_by=business.user,
                business_responded_at=at(day + datetime.timedelta(days=1), 10))
            DailyPayment.objects.filter(pk=payment.pk).update(recorded_at=at(day, 19))

    returned = ProgrammeMoney.objects.create(programme=programme, kind=MoneyKind.RETURN, amount=RETURN,
                                             on_date=RETURNED, reference="SAMPLE-RET-1222", recorded_by=actor,
                                             note="إعادة المتبقي (مثال)")
    ProgrammeMoney.objects.filter(pk=returned.pk).update(recorded_at=at(RETURNED, 11))
    return programme
