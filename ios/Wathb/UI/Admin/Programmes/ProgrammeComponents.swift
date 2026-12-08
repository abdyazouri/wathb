import SwiftUI

/// Loading that may take long: the free demo server sleeps and its first answer can take about a minute, so after a
/// few seconds the spinner says so instead of looking stuck. Errors come only from the request itself.
struct WakingLoadingView: View {
    @State private var slow = false

    var body: some View {
        VStack(spacing: 14) {
            ProgressView().controlSize(.large).tint(Brand.primary)
            if slow {
                Text("الخادم يستيقظ، قد يستغرق ذلك دقيقة…")
                    .font(.wathb(14)).foregroundStyle(Brand.muted).multilineTextAlignment(.center)
            }
        }
        .frame(maxWidth: .infinity, minHeight: 260)
        .task {
            try? await Task.sleep(for: .seconds(4))
            withAnimation { slow = true }
        }
    }
}

/// A section heading inside the admin pages.
struct SectionHeading: View {
    let title: String
    var trailing: AnyView? = nil

    var body: some View {
        HStack {
            Text(title).font(.wathb(17, .bold))
            Spacer()
            trailing
        }
        .padding(.top, 6)
    }
}

/// The message under a field the check refused.
struct FieldError: View {
    let text: String?

    var body: some View {
        if let text { Text(text).font(.wathb(13)).foregroundStyle(Brand.error) }
    }
}

/// A labelled picker in a field box (menu style), for categories, kinds, institutions…
struct MenuField: View {
    let label: String
    @Binding var selection: String
    let options: [(String, String)]
    var placeholder = "اختر"
    var disabled = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label).font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
            Menu {
                ForEach(options, id: \.0) { value, title in
                    Button(title) { selection = value }
                }
            } label: {
                HStack {
                    Text(options.first { $0.0 == selection }?.1 ?? placeholder)
                        .foregroundStyle(selection.isEmpty ? Brand.muted : .primary)
                    Spacer()
                    Image(systemName: "chevron.down").font(.system(size: 13)).foregroundStyle(Brand.muted)
                }
                .font(.wathb(17))
                .fieldBox()
            }
            .disabled(disabled)
            .opacity(disabled ? 0.5 : 1)
        }
    }
}

/// An amount typed in shekels (Arabic or Latin digits), with «₪».
struct ShekelField: View {
    let label: String
    @Binding var text: String
    var disabled = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label).font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
            HStack {
                TextField("٠", text: $text)
                    .keyboardType(.decimalPad)
                    .multilineTextAlignment(.trailing)
                    .font(.wathb(17))
                Text("₪").foregroundStyle(Brand.muted)
            }
            .fieldBox()
            .disabled(disabled)
            .opacity(disabled ? 0.5 : 1)
        }
    }
}

/// «المؤسسات والبرامج»: the admin creates institutions, their members and simple programmes, and delegates each
/// programme to an institution.
struct InstitutionsProgrammesView: View {
    var body: some View {
        ScrollView {
            VStack(spacing: 10) {
                AdminToolRow(title: "المؤسسات", subtitle: "الجهات وأعضاؤها، وروابط الدخول", icon: "building.columns.fill") {
                    InstitutionsView()
                }
                AdminToolRow(title: "البرامج", subtitle: "إنشاء برنامج بسيط وتفويضه لمؤسسة، والمنشآت والملخّص",
                             icon: "chart.bar.doc.horizontal.fill") {
                    ProgrammesView()
                }
            }
            .padding(16)
        }
        .background(Brand.background)
        .navigationTitle("المؤسسات والبرامج")
        .navigationBarTitleDisplayMode(.inline)
    }
}
