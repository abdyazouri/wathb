import SwiftUI

/// «مؤهلي» in the worker's profile (docs/PLACEMENTS.md, section 7): education, speciality, years, syndicate, a reference,
/// and the two consents with their texts. No document upload while the server says documents are off; never a national
/// ID. Shown only while the server's rules say placements are on and the worker has something to show.
@MainActor
@Observable
final class QualificationModel {
    var qualification: Qualification?
    var error: String?
    var busy = false
    let client: any PlacementsClient

    init(client: any PlacementsClient = LivePlacementsClient()) { self.client = client }

    func load() async {
        do { qualification = try await client.qualification(); error = nil } catch { self.error = error.localizedDescription }
    }

    func save(_ r: QualificationUpdateRequest) async throws {
        busy = true; defer { busy = false }
        qualification = try await client.updateQualification(r)
    }

    func consent(_ kind: String, given: Bool) async throws {
        busy = true; defer { busy = false }
        qualification = try await client.consent(kind: kind, given: given)
    }
}

struct QualificationSection: View {
    @Binding var toast: String?
    @State private var model = QualificationModel()
    @State private var education = "NONE"
    @State private var speciality = ""
    @State private var year = ""
    @State private var years = ""
    @State private var syndicateName = ""
    @State private var syndicateNumber = ""
    @State private var referenceName = ""
    @State private var referencePhone = ""
    @State private var consentFor: ConsentPrompt?
    private let state = PlacementsState.shared

    struct ConsentPrompt: Identifiable { let kind: String; let text: String; var id: String { kind } }

    var body: some View {
        if state.workerShows {
            VStack(alignment: .leading, spacing: 10) {
                Divider()
                Text("مؤهلي").font(.wathb(17, .medium)).foregroundStyle(Brand.primary)
                Muted("يراه أعضاء المؤسسة التي أنت على قائمة برنامجها وفريق وَثْب. لا يُطلب رقم هوية.")
                if let q = model.qualification {
                    if let t = q.trust {
                        let checked = (t.documentChecked ?? []).count
                        let labels = t.labels ?? [:]
                        Muted("مستوى التوثيق: \(labels["DECLARED"] ?? "مصرَّح به")"
                              + (checked > 0 ? " · \(labels["DOCUMENT_CHECKED"] ?? "موثّق بمستند") (\(checked.arabic))" : "")
                              + ((t.provenByWorkDays ?? 0) > 0 ? " · \(labels["PROVEN_BY_WORK"] ?? "مثبت بالعمل"): \((t.provenByWorkDays ?? 0).arabic) يومًا" : ""))
                    }
                    // each picker with its label beside it (a menu picker alone shows only its value)
                    labelled("المستوى التعليمي") {
                        Picker("المستوى التعليمي", selection: $education) {
                            ForEach(q.options("education_level"), id: \.0) { Text($0.1).tag($0.0) }
                        }
                    }
                    let specialities = q.options("speciality")
                    labelled("التخصص") {
                        Picker("التخصص", selection: $speciality) {
                            Text("بلا تخصص").tag("")
                            ForEach(specialities, id: \.0) { Text($0.1).tag($0.0) }
                        }
                    }
                    if specialities.isEmpty { Muted("قائمة التخصصات لم تصل من الخادم بعد.") }
                    HStack(spacing: 8) {
                        FormField(label: "سنة التخرج", text: $year, keyboard: .numberPad, arabicDigits: true)
                        FormField(label: "سنوات الخبرة", text: $years, keyboard: .numberPad, arabicDigits: true)
                    }
                    FormField(label: "النقابة (اختياري)", text: $syndicateName)
                    FormField(label: "رقم العضوية (اختياري)", text: $syndicateNumber)
                    FormField(label: "جهة عمل سابقة للمرجعية (اختياري)", text: $referenceName)
                    FormField(label: "هاتف المرجعية (اختياري)", text: $referencePhone, keyboard: .phonePad, contentType: .telephoneNumber)
                    // the truth about this number: no institution or business reads it; it only links the reference to a verified business by name
                    Muted("لا يظهر الرقم للمؤسسات ولا للمنشآت ولا في صفحات المؤهل. يُستخدم فقط لمطابقته برقم منشأة موثّقة في وَثْب، فيظهر اسم المنشأة للمؤسسة بجانب المرجعية.")
                    LoadingButton(title: "حفظ المؤهل", loading: model.busy, action: save)
                    // the upload consent is asked only once uploads are on; the line below says why it is not here
                    ForEach((q.consents ?? [:]).keys.sorted().filter { $0 != "DOCUMENT_UPLOAD" || q.uploadsEnabled }, id: \.self) { kind in
                        let c = q.consents![kind]!
                        HStack {
                            VStack(alignment: .leading, spacing: 2) {
                                Text(kind == "DOCUMENT_UPLOAD" ? "رفع مستند المؤهل" : "الظهور للمؤسسات كمرشَّح").font(.wathb(16))
                                Button("اقرأ نص الموافقة") { consentFor = ConsentPrompt(kind: kind, text: c.text ?? "") }.font(.wathb(13, .medium))
                            }
                            Spacer()
                            Toggle("", isOn: Binding(get: { c.isGiven }, set: { on in
                                if on { consentFor = ConsentPrompt(kind: kind, text: c.text ?? "") } else { run { try await model.consent(kind, given: false); toast = "سُحبت موافقتك" } }
                            }))
                            .labelsHidden().tint(Brand.primary).disabled(model.busy)
                        }
                    }
                    if !q.uploadsEnabled { Muted("رفع المستند غير متاح حاليًا؛ توثيق المؤهل بمستند تسجّله المؤسسة بعد الاطلاع عليه.") }
                } else if let error = model.error {
                    MessageView(message: error, isError: true) { Task { await model.load() } }
                } else {
                    ProgressView()
                }
            }
            .task { if model.qualification == nil { await model.load(); fill() } }
            .alert(item: $consentFor) { prompt in
                // one title and flowing paragraphs: the server's text opens with its own title line and wraps its sentences
                let parts = PlacementLogic.consentParts(title: prompt.kind == "DOCUMENT_UPLOAD" ? "رفع مستند المؤهل" : "الظهور للمؤسسات كمرشَّح", text: prompt.text)
                return Alert(title: Text(parts.title),
                      message: Text(parts.body),
                      primaryButton: .default(Text("أوافق")) { run { try await model.consent(prompt.kind, given: true); toast = "سُجِّلت موافقتك" } },
                      secondaryButton: .cancel(Text("ليس الآن")))
            }
        }
    }

    private func labelled<P: View>(_ label: String, @ViewBuilder picker: () -> P) -> some View {
        HStack {
            Text(label).font(.wathb(15)).foregroundStyle(Brand.muted)
            Spacer()
            picker().pickerStyle(.menu).font(.wathb(15)).labelsHidden()
        }
    }

    private func fill() {
        guard let q = model.qualification else { return }
        education = q.educationLevel ?? "NONE"
        speciality = q.speciality ?? ""
        year = q.graduationYear.map { String($0) } ?? ""
        years = q.yearsExperience.map { String($0) } ?? ""
        syndicateName = q.syndicateName ?? ""
        syndicateNumber = q.syndicateNumber ?? ""
        referenceName = q.referenceName ?? ""
        referencePhone = q.referencePhone ?? ""
    }

    private func save() {
        run {
            try await model.save(QualificationUpdateRequest(
                educationLevel: education, speciality: speciality.isEmpty ? nil : speciality,
                graduationYear: Int(year.asciiDigits), yearsExperience: Int(years.asciiDigits),
                syndicateName: syndicateName.trimmed, syndicateNumber: syndicateNumber.trimmed,
                referenceName: referenceName.trimmed, referencePhone: referencePhone.trimmed))
            toast = "حُفظ المؤهل"
        }
    }

    private func run(_ action: @escaping () async throws -> Void) {
        Task { do { try await action() } catch { toast = error.localizedDescription } }
    }
}
