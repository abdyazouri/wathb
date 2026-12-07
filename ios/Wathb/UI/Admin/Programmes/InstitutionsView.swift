import SwiftUI

/// «المؤسسات»: the institutions (name, kind, number of programmes) and «مؤسسة جديدة».
struct InstitutionsView: View {
    @State private var rows: [InstitutionRow]?
    @State private var error: String?
    @State private var creating = false
    @State private var toast: String?

    var body: some View {
        ScrollView {
            LazyVStack(spacing: 8) {
                if let rows {
                    if rows.isEmpty { MessageView(message: "لا مؤسسات بعد. أنشئ أول مؤسسة.") }
                    ForEach(rows) { row in
                        NavigationLink { InstitutionDetailView(id: row.id, name: row.name) } label: { rowView(row) }
                            .buttonStyle(.plain)
                    }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    WakingLoadingView()
                }
            }
            .padding(16)
        }
        .refreshable { await load() }
        .background(Brand.background)
        .navigationTitle("المؤسسات")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button { creating = true } label: { Label("مؤسسة جديدة", systemImage: "plus") }
            }
        }
        .task { await load() }
        .sheet(isPresented: $creating) {
            NewInstitutionSheet { created in
                toast = "أُنشئت «\(created.name)»"
                Task { await load() }
            }
        }
        .toast($toast)
    }

    private func rowView(_ row: InstitutionRow) -> some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 4) {
                Text(row.name).font(.wathb(16, .medium))
                Text(ProgrammeLabels.kind(row.kind)).font(.wathb(13)).foregroundStyle(Brand.muted)
            }
            Spacer()
            Text("البرامج: \((row.programmesCount ?? 0).arabic)").font(.wathb(13)).foregroundStyle(Brand.muted)
        }
        .card()
    }

    private func load() async {
        do { rows = try await API.institutions(); error = nil }
        catch { if rows == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

/// «مؤسسة جديدة»: name and kind.
struct NewInstitutionSheet: View {
    let onCreated: (InstitutionRow) -> Void
    @State private var name = ""
    @State private var kind = "ASSOCIATION"
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    FormField(label: "اسم المؤسسة", text: $name)
                    MenuField(label: "النوع", selection: $kind, options: ProgrammeLabels.kinds)
                    if kind == "WATHB_FUND" {
                        Note(text: "برامج صندوق وَثْب مسار تمويلها «صندوق وَثْب» دائمًا.", background: Brand.cream)
                    }
                    FieldError(text: error)
                    LoadingButton(title: "إنشاء المؤسسة", loading: busy) { create() }
                        .disabled(name.isBlank)
                }
                .padding(20)
            }
            .navigationTitle("مؤسسة جديدة")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func create() {
        busy = true
        Task {
            defer { busy = false }
            do {
                let created = try await API.createInstitution(name: name.trimmed, kind: kind)
                onCreated(created)
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

/// An institution: its members (with «عضو جديد» and «رابط جديد») and its programmes.
struct InstitutionDetailView: View {
    let id: Int
    let name: String
    @State private var detail: InstitutionDetail?
    @State private var error: String?
    @State private var addingMember = false
    @State private var renewing: InstitutionMember?
    @State private var renewBusy = false
    /// The one-time link on screen: kept only while its sheet is open.
    @State private var link: MemberLink?
    @State private var pendingLink: MemberLink?
    @State private var toast: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                if let detail {
                    Text(ProgrammeLabels.kind(detail.kind)).font(.wathb(14)).foregroundStyle(Brand.muted)
                    SectionHeading(title: "الأعضاء", trailing: AnyView(
                        Button { addingMember = true } label: { Label("عضو جديد", systemImage: "person.badge.plus") }
                            .font(.wathb(15, .medium))))
                    if detail.members.isEmpty { Note(text: "لا أعضاء بعد.", background: Brand.cream) }
                    ForEach(detail.members) { memberRow($0) }
                    SectionHeading(title: "البرامج")
                    if detail.programmes.isEmpty {
                        Note(text: "لا برامج لهذه المؤسسة بعد. أنشئ برنامجًا من «البرامج».", background: Brand.cream)
                    }
                    ForEach(detail.programmes) { p in
                        NavigationLink { ProgrammeDetailView(id: p.id, name: p.name) } label: { ProgrammeRow(programme: p) }
                            .buttonStyle(.plain)
                    }
                } else if let error {
                    MessageView(message: error, isError: true) { Task { await load() } }
                } else {
                    WakingLoadingView()
                }
            }
            .padding(16)
        }
        .refreshable { await load() }
        .background(Brand.background)
        .navigationTitle(detail?.name ?? name)
        .navigationBarTitleDisplayMode(.inline)
        .task { await load() }
        .sheet(isPresented: $addingMember, onDismiss: {
            link = pendingLink  // the new member's link, shown once after their sheet has closed
            pendingLink = nil
        }) {
            NewMemberSheet(institution: id) { created in
                pendingLink = created
                Task { await load() }
            }
        }
        .sheet(item: Binding(get: { link.map(LinkItem.init) }, set: { if $0 == nil { link = nil } })) { item in
            MemberLinkSheet(link: item.link)
        }
        .alert("رابط جديد", isPresented: Binding(get: { renewing != nil }, set: { if !$0 { renewing = nil } }),
               presenting: renewing) { member in
            Button("إصدار رابط جديد") { renew(member) }
            Button("تراجع", role: .cancel) {}
        } message: { member in
            Text("رابط جديد لتعيين كلمة مرور «\(member.name)». الرابط الجديد يُبطل السابق.")
        }
        .toast($toast)
    }

    private func memberRow(_ m: InstitutionMember) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top) {
                Text(m.name).font(.wathb(16, .medium))
                Spacer()
                StatusBadge(text: ProgrammeLabels.role(m.role), color: Brand.primary)
            }
            Text(m.email).font(.wathb(14)).foregroundStyle(Brand.muted)
                .environment(\.layoutDirection, .leftToRight)
            if !m.hasPassword {
                Text("لم يعيّن كلمة المرور بعد").font(.wathb(13)).foregroundStyle(Color(hex: 0x8A5A00))
            }
            Button { renewing = m } label: {
                if renewBusy && renewing?.id == m.id { ProgressView() } else { Label("رابط جديد", systemImage: "link") }
            }
            .font(.wathb(14, .medium))
            .disabled(renewBusy)
            Text("الرابط الجديد يُبطل السابق.").font(.wathb(12)).foregroundStyle(Brand.muted)
        }
        .card()
    }

    private func renew(_ member: InstitutionMember) {
        renewBusy = true
        Task {
            defer { renewBusy = false; renewing = nil }
            do { link = try await API.newMemberLink(institution: id, member: member.id) }
            catch { toast = error.localizedDescription }
        }
    }

    private func load() async {
        do { detail = try await API.institution(id); error = nil }
        catch { if detail == nil { self.error = error.localizedDescription } else { toast = error.localizedDescription } }
    }
}

private struct LinkItem: Identifiable {
    let link: MemberLink
    var id: String { link.setPasswordLink }
}

/// «عضو جديد»: name, email and role. The member's one-time link follows.
struct NewMemberSheet: View {
    let institution: Int
    let onCreated: (MemberLink) -> Void
    @State private var name = ""
    @State private var email = ""
    @State private var role = "MANAGER"
    @State private var busy = false
    @State private var error: String?
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    FormField(label: "الاسم", text: $name)
                    FormField(label: "البريد الإلكتروني", text: $email, keyboard: .emailAddress, contentType: .emailAddress)
                    VStack(alignment: .leading, spacing: 6) {
                        Text("الدور").font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
                        Picker("الدور", selection: $role) {
                            ForEach(ProgrammeLabels.roles, id: \.0) { Text($0.1).tag($0.0) }
                        }
                        .pickerStyle(.segmented)
                    }
                    FieldError(text: error)
                    LoadingButton(title: "إضافة العضو", loading: busy) { create() }
                        .disabled(name.isBlank || !email.contains("@"))
                }
                .padding(20)
            }
            .navigationTitle("عضو جديد")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .cancellationAction) { Button("إلغاء") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
    }

    private func create() {
        busy = true
        Task {
            defer { busy = false }
            do {
                let created = try await API.createMember(
                    institution: institution,
                    MemberCreateRequest(name: name.trimmed, email: email.trimmed.lowercased(), role: role, language: "ar"))
                onCreated(created)  // before dismissing: the link is shown once the sheet has closed
                dismiss()
            } catch { self.error = error.localizedDescription }
        }
    }
}

/// The one-time link, shown once with a share button. Nothing keeps it after this sheet closes.
struct MemberLinkSheet: View {
    let link: MemberLink
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    Text("رابط تعيين كلمة المرور لـ«\(link.member.name)»").font(.wathb(16, .medium))
                    Text(link.setPasswordLink)
                        .font(.system(size: 14, design: .monospaced))
                        .textSelection(.enabled)
                        .privacySensitive()
                        .environment(\.layoutDirection, .leftToRight)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(12)
                        .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
                    Note(text: "أرسل الرابط لصاحبه فقط. صالح \(link.linkValidHours.arabic) ساعة.", background: Brand.cream)
                    if let url = URL(string: link.setPasswordLink) {
                        ShareLink(item: url) { Label("مشاركة الرابط", systemImage: "square.and.arrow.up") }
                            .buttonStyle(PrimaryButtonStyle())
                    }
                    Text("لن يظهر هذا الرابط مرة أخرى. إن ضاع، أصدر «رابط جديد».")
                        .font(.wathb(13)).foregroundStyle(Brand.muted)
                }
                .padding(20)
            }
            .navigationTitle("رابط لمرة واحدة")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("تم") { dismiss() } } }
        }
        .environment(\.layoutDirection, .rightToLeft)
        .interactiveDismissDisabled()
    }
}
