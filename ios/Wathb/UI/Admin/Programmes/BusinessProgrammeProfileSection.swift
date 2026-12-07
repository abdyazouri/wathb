import SwiftUI

/// «فئة المنشأة وقدرتها» on the admin business page: the category of its work opportunities and how many Wathb
/// workers a day it can take. Used for programme suggestions and the weekly cap (capacity × operating days).
struct BusinessProgrammeProfileSection: View {
    let business: AdminBusiness
    @State private var category: String
    @State private var capacity: String
    @State private var busy = false
    @State private var message: String?
    @State private var failed = false

    init(business: AdminBusiness) {
        self.business = business
        _category = State(initialValue: business.category ?? "")
        _capacity = State(initialValue: business.capacity.map { String($0) } ?? "")
    }

    private var capacityValue: Int? { Int(capacity.asciiDigits) }
    private var capacityInvalid: Bool { !capacity.isBlank && !(1...1000).contains(capacityValue ?? 0) }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("فئة المنشأة وقدرتها").font(.wathb(15, .bold))
            MenuField(label: "الفئة", selection: $category, options: [("", "بلا فئة")] + ProgrammeLabels.categories)
            FormField(label: "القدرة: عدد عمال وَثْب في اليوم", text: $capacity, keyboard: .numberPad)
            if capacityInvalid { FieldError(text: "القدرة من ١ إلى ١٠٠٠، أو اتركها فارغة.") }
            if let message {
                Text(message).font(.wathb(14)).foregroundStyle(failed ? Brand.error : Brand.primary)
            }
            LoadingButton(title: "حفظ الفئة والقدرة", loading: busy) { save() }
                .disabled(capacityInvalid)
        }
        .padding(.top, 8)
    }

    private func save() {
        busy = true
        message = nil
        Task {
            defer { busy = false }
            do {
                let saved = try await API.setProgrammeProfile(business: business.id, category: category,
                                                              capacity: capacity.isBlank ? nil : capacityValue)
                category = saved.category
                capacity = saved.capacity.map { String($0) } ?? ""
                failed = false
                message = "حُفظت الفئة والقدرة"
            } catch {
                failed = true
                message = error.localizedDescription
            }
        }
    }
}
