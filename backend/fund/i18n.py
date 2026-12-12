"""Text of the donor portal (/donor/): English by default, Arabic (RTL)."""

TEXT = {
    "en": {
        "dir": "ltr", "other_lang": "ar", "other_lang_name": "العربية", "sep": " · ",
        "fund": "Wathb Fund", "portal": "Donor portal",
        "money_path": "Donations are received on Chuffed and transferred to the Wathb Fund's dedicated account in Gaza.",
        "sign_in": "Sign in", "email": "Email", "code": "Reference code", "code_hint": "WTHB-XXXX-XXXX, from your email",
        "login_failed": "That email and reference code do not match a donation.",
        "login_locked": "Too many attempts. Try again in 15 minutes.", "sign_out": "Sign out",
        "choose": "Choose a kind of work", "change": "Change",
        "choose_intro": "Choose where your donation goes. You can change it until it is first used.",
        "most_needed": "Where it's most needed", "save": "Save", "locked": "This donation is already in use.",
        "err_unknown_category": "Please choose one of the kinds of work listed.",
        "err_no_programme": "No fund programme is waiting for money right now. Please choose a kind of work.",
        "your_donations": "Your donations",
        "no_programmes_yet": ("No programme is open yet. Your donation is safe, and you can choose a kind of "
                              "work once the first programme opens."),
        "err_generic": "That did not work. Please try again.",
        "running": "Running programmes", "running_intro": "Fund programmes running today; yours first.",
        "last_week": "Last funded week", "waiting": "Waiting for funding", "none_running": "No fund programme is running today.",
        "your_impact": "Your impact", "category": "Kind of work", "no_category": "Not chosen yet",
        "reference": "Reference",
        "tl_chuffed": "Received on Chuffed", "tl_transit": "On its way to Gaza", "tl_fund": "In the Gaza fund",
        "tl_wages": "Being paid as wages", "tl_used": "Fully used",
        "tl_direct": "Arrived directly in the Gaza fund", "direct_donation": "Direct donation",
        "after_broker_fee": "(after the exchange office's fee in Gaza, {fee})",
        "credited": "Credited (after the declared fee)", "used": "Used", "days_funded": "Work days funded",
        "week_of": "Week of", "reached": "Reached",
        "privacy": "Workers are never named. Businesses are named only if they agreed.",
    },
    "ar": {
        "dir": "rtl", "other_lang": "en", "other_lang_name": "English", "sep": "، ",  # «·» reads as «٠»
        "fund": "صندوق وَثْب", "portal": "بوابة المتبرّع",
        "money_path": "تُستقبل التبرعات على Chuffed وتُحوَّل إلى حساب صندوق وَثْب المخصص في غزة.",
        "sign_in": "دخول", "email": "البريد الإلكتروني", "code": "الرقم المرجعي", "code_hint": "WTHB-XXXX-XXXX، من بريدك",
        "login_failed": "البريد والرقم المرجعي لا يطابقان تبرعًا.",
        "login_locked": "محاولات كثيرة. حاول مجددًا بعد ١٥ دقيقة.", "sign_out": "خروج",
        "choose": "اختر نوع العمل", "change": "تغيير",
        "choose_intro": "اختر أين يذهب تبرعك. يمكنك تغييره إلى أن يُستعمل أول مرة.",
        "most_needed": "حيث الحاجة أكبر", "save": "حفظ", "locked": "هذا التبرع قيد الاستعمال.",
        "err_unknown_category": "اختر نوعًا من أنواع العمل المعروضة.",
        "err_no_programme": "لا برنامج في الصندوق ينتظر مالًا الآن. اختر نوع العمل بنفسك.",
        "your_donations": "تبرعاتك",
        "no_programmes_yet": "لا برامج مفتوحة بعد. تبرعك محفوظ، وتستطيع اختيار نوع العمل حين يُفتح أول برنامج.",
        "err_generic": "لم ينجح ذلك. حاول مرة أخرى.",
        "running": "البرامج الجارية", "running_intro": "برامج الصندوق الجارية اليوم، وبرامج فئاتك أولًا.",
        "last_week": "آخر أسبوع مُوّل", "waiting": "بانتظار التمويل", "none_running": "لا برنامج للصندوق يجري اليوم.",
        "your_impact": "أثر تبرعاتك", "category": "نوع العمل", "no_category": "لم يُختر بعد",
        "reference": "المرجع",
        "tl_chuffed": "وصل على Chuffed", "tl_transit": "في الطريق إلى غزة", "tl_fund": "في صندوق غزة",
        "tl_wages": "يُدفع أجورًا", "tl_used": "استُعمل كله",
        "tl_direct": "وصل مباشرة إلى صندوق غزة", "direct_donation": "تبرع مباشر",
        "after_broker_fee": "(بعد رسوم الصرّاف في غزة، {fee})",
        "credited": "المُودَع (بعد الرسوم المعلنة)", "used": "المُستعمل", "days_funded": "أيام عمل مُوّلت",
        "week_of": "أسبوع", "reached": "وصل إلى",
        "privacy": "لا تُذكر أسماء العمال أبدًا، ولا أسماء المنشآت إلا بموافقتها.",
    },
}


def text(lang):
    return TEXT["ar" if lang == "ar" else "en"]
