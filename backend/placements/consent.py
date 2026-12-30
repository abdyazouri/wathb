"""The two qualification consents (docs/PLACEMENTS.md, section 7), apart from the app's versioned consent
(accounts.consent, which this phase does not change). Each is a separate record (placements.models.QualificationConsent)
with the version of the text the worker saw. Raise a version when its text changes."""

DOCUMENT_CONSENT_VERSION = 1
DOCUMENT_CONSENT_TEXT = """رفع مستند المؤهل

المستند الذي ترفعه (شهادة أو ما يثبت مؤهلك) يُحفظ في تطبيق وَثْب، ولا يراه إلا:
١. أعضاء المؤسسة التي أنت على قائمة أحد برامجها.
٢. فريق وَثْب.

لا يراه أبدًا: المنشآت والجهات المستضيفة، ولا المانحون، ولا المؤسسات الأخرى، ولا العمال الآخرون.
لا يتحقق وَثْب من المستند بنفسه؛ المؤسسة هي التي تطّلع عليه لبرنامجها.
يمكنك حذف المستند أو سحب هذه الموافقة في أي وقت من ملفك."""

CANDIDATE_CONSENT_VERSION = 1
CANDIDATE_CONSENT_TEXT = """الظهور للمؤسسات كمرشَّح

بموافقتك، تظهر بيانات مؤهلك (اسمك ومدينتك وتخصصك ومستواك التعليمي وسنوات خبرتك ومستوى التوثيق) لأعضاء المؤسسات التي تدير
برامج تشغيل ممتدة في تطبيق وَثْب، ليختاروا منها مرشَّحين لقوائم برامجهم.
لا يظهر رقم هاتفك ولا مستندك إلا بعد أن تضيفك مؤسسة إلى قائمة برنامجها.
هذه الموافقة متوقفة ما لم تفعّلها، ويمكنك سحبها في أي وقت من ملفك."""

TEXTS = {
    "DOCUMENT_UPLOAD": (DOCUMENT_CONSENT_VERSION, DOCUMENT_CONSENT_TEXT),
    "CANDIDATE_VISIBILITY": (CANDIDATE_CONSENT_VERSION, CANDIDATE_CONSENT_TEXT),
}
