import SwiftUI

// MARK: - Buttons

struct PrimaryButtonStyle: ButtonStyle {
    var color: Color = Brand.primary
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.wathb(16, .medium))
            .foregroundStyle(.white)
            .frame(maxWidth: .infinity, minHeight: 50)
            .background(color.opacity(isEnabled ? (configuration.isPressed ? 0.8 : 1) : 0.4),
                        in: RoundedRectangle(cornerRadius: 12))
    }
}

struct OutlineButtonStyle: ButtonStyle {
    var color: Color = Brand.primary
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        configuration.label
            .font(.wathb(16, .medium))
            .foregroundStyle(color.opacity(isEnabled ? 1 : 0.4))
            .frame(maxWidth: .infinity, minHeight: 46)
            .background(color.opacity(configuration.isPressed ? 0.08 : 0), in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(color.opacity(isEnabled ? 0.7 : 0.3), lineWidth: 1))
    }
}

/// A primary button that shows a spinner while `loading`.
struct LoadingButton: View {
    let title: String
    var loading = false
    var color: Color = Brand.primary
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            if loading { ProgressView().tint(.white) } else { Text(title) }
        }
        .buttonStyle(PrimaryButtonStyle(color: color))
        .disabled(loading)
    }
}

// MARK: - Containers

struct CardModifier: ViewModifier {
    func body(content: Content) -> some View {
        content
            .padding(16)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Brand.card, in: RoundedRectangle(cornerRadius: 16))
            .shadow(color: .black.opacity(0.06), radius: 6, y: 2)
    }
}

extension View {
    func card() -> some View { modifier(CardModifier()) }
}

/// A coloured note inside a card (reminders, warnings, confirmations).
struct Note: View {
    let text: String
    var background: Color = Brand.successContainer
    var foreground: Color = .primary

    var body: some View {
        Text(text)
            .font(.wathb(14))
            .foregroundStyle(foreground)
            .padding(.horizontal, 12).padding(.vertical, 8)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(background, in: RoundedRectangle(cornerRadius: 8))
    }
}

struct StatusBadge: View {
    let text: String
    let color: Color

    var body: some View {
        Text(text)
            .font(.wathb(12, .medium))
            .foregroundStyle(color)
            .padding(.horizontal, 8).padding(.vertical, 4)
            .background(color.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
    }
}

/// "label  value" line used on job and task details.
struct DetailRow: View {
    let label: String
    let value: String

    var body: some View {
        HStack(alignment: .top) {
            Text(label).foregroundStyle(Brand.muted).frame(maxWidth: .infinity, alignment: .leading)
            Text(value).frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.wathb(15))
    }
}

// MARK: - States

struct LoadingView: View {
    var body: some View {
        ProgressView().controlSize(.large).tint(Brand.primary)
            .frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

struct MessageView: View {
    let message: String
    var isError = false
    var retry: (() -> Void)?

    var body: some View {
        VStack(spacing: 16) {
            Text(message)
                .font(.wathb(16))
                .foregroundStyle(isError ? Brand.error : Brand.muted)
                .multilineTextAlignment(.center)
            if let retry {
                Button("إعادة المحاولة", action: retry).buttonStyle(PrimaryButtonStyle()).frame(maxWidth: 220)
            }
        }
        .padding(24)
        .frame(maxWidth: .infinity, minHeight: 320)
    }
}

// MARK: - Fields

struct FormField: View {
    let label: String
    @Binding var text: String
    var keyboard: UIKeyboardType = .default
    var contentType: UITextContentType?
    /// Show typed digits as Arabic-Indic (٠–٩), like the rest of the app. Never for phone numbers.
    var arabicDigits = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label).font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
            if arabicDigits {
                // Mapped as typed, in the text field's own delegate: rewriting the binding afterwards (onChange)
                // raced with fast typing and lost keystrokes («45» became «٤»).
                ArabicDigitsTextField(text: $text, keyboard: keyboard).fieldBox()
            } else {
                field
                    .font(.wathb(17))
                    .keyboardType(keyboard)
                    .textContentType(contentType)
                    .autocorrectionDisabled()
                    .textInputAutocapitalization(.never)
                    .fieldBox()
            }
        }
    }

    /// A digits field sits on the left (see isDigits). Any other field sits on the right, while typing and after:
    /// with `.leading` the text follows its own direction once the keyboard closes, so a reference such as
    /// «48251344» jumped to the left. An explicit right edge (trailing in a left-to-right field) does not move.
    @ViewBuilder private var field: some View {
        if keyboard.isDigits {
            TextField("", text: $text).multilineTextAlignment(.trailing)
        } else {
            TextField("", text: $text).multilineTextAlignment(.trailing).environment(\.layoutDirection, .leftToRight)
        }
    }
}

extension Locale {
    /// Arabic with Arabic-Indic digits, for date and time pickers (plain «ar» shows Latin digits on iOS 26).
    static let arabicDigits = Locale(identifier: "ar@numbers=arab")
}

extension UIKeyboardType {
    /// In this right-to-left app, a field with a digits keyboard shows nothing while it is being
    /// edited (the typed number is there but drawn outside the box), e.g. after coming back from
    /// another app. Trailing alignment keeps it visible, on the left where digits sit anyway.
    var isDigits: Bool { [.phonePad, .numberPad, .decimalPad, .asciiCapableNumberPad].contains(self) }
}

/// Password with the «إظهار كلمة المرور» eye, like the Android screens.
struct PasswordField: View {
    var label = "كلمة المرور"
    @Binding var text: String
    var contentType: UITextContentType = .password
    @State private var visible = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(label).font(.wathb(14, .medium)).foregroundStyle(Brand.muted)
            HStack {
                Group {
                    if visible { TextField("", text: $text) } else { SecureField("", text: $text) }
                }
                .font(.wathb(17))
                .textContentType(contentType)
                .autocorrectionDisabled()
                .textInputAutocapitalization(.never)
                Button { visible.toggle() } label: {
                    Image(systemName: visible ? "eye.slash" : "eye").foregroundStyle(Brand.muted)
                }
                .accessibilityLabel(visible ? "إخفاء كلمة المرور" : "إظهار كلمة المرور")
            }
            .fieldBox()
        }
    }
}

extension View {
    func fieldBox() -> some View {
        padding(.horizontal, 14).frame(minHeight: 50)
            .background(Brand.field, in: RoundedRectangle(cornerRadius: 12))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(Brand.border, lineWidth: 1))
    }
}

// MARK: - Toast

/// A short message at the bottom of the screen (the Android snackbar).
struct ToastModifier: ViewModifier {
    @Binding var message: String?

    func body(content: Content) -> some View {
        content.overlay(alignment: .bottom) {
            if let message {
                Text(message)
                    .font(.wathb(15))
                    .foregroundStyle(.white)
                    .multilineTextAlignment(.leading)
                    .padding(.horizontal, 16).padding(.vertical, 12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(Color(hex: 0x313033), in: RoundedRectangle(cornerRadius: 12))
                    .padding(.horizontal, 16).padding(.bottom, 12)
                    .transition(.move(edge: .bottom).combined(with: .opacity))
                    .onTapGesture { self.message = nil }
                    .task(id: message) {
                        try? await Task.sleep(for: .seconds(4))
                        withAnimation { self.message = nil }
                    }
            }
        }
        .animation(.easeInOut(duration: 0.2), value: message)
    }
}

extension View {
    func toast(_ message: Binding<String?>) -> some View { modifier(ToastModifier(message: message)) }
}

// MARK: - Support

struct SupportWhatsappButton: View {
    @Environment(\.openURL) private var openURL
    private var session: Session { .shared }

    var body: some View {
        let digits = session.supportWhatsapp.filter { $0.isNumber }
        if !digits.isEmpty, let url = URL(string: "https://wa.me/\(digits)") {
            Button { openURL(url) } label: {
                Label("تواصل مع الدعم", systemImage: "headphones")
            }
            .buttonStyle(PrimaryButtonStyle(color: Brand.secondary))
        }
    }
}

// MARK: - Contact links

enum Contact {
    static func call(_ phone: String) -> URL? { URL(string: "tel:\(phone.localPhone)") }
    static func whatsapp(_ phone: String) -> URL? { URL(string: "https://wa.me/\(phone.filter { $0.isNumber })") }
}

/// «هذه الفرصة مدعومة من …»: an opportunity in an open programme.
/// «مدعومة» / «غير مدعومة» as the server says it; the older line (programmeNote) when the server sent no support.
struct SupportBadge: View {
    let support: JobSupport?
    var fallback: String? = nil

    var body: some View {
        if let support, !support.text.isBlank {
            if support.supported {
                SupportedLabel(text: support.text)
            } else {
                Label(support.text, systemImage: "exclamationmark.circle")
                    .font(.wathb(13, .medium))
                    .foregroundStyle(Brand.error)
                    .padding(.horizontal, 10).padding(.vertical, 6)
                    .background(Brand.errorContainer, in: RoundedRectangle(cornerRadius: 8))
            }
        } else if let fallback, !fallback.isBlank {
            SupportedLabel(text: fallback)
        }
    }
}

struct SupportedLabel: View {
    let text: String

    var body: some View {
        Label(text, systemImage: "hand.raised.fill")
            .font(.wathb(13, .medium))
            .foregroundStyle(Brand.primary)
            .padding(.horizontal, 10).padding(.vertical, 6)
            .background(Brand.successContainer, in: RoundedRectangle(cornerRadius: 8))
    }
}

/// Typing into a number field with Arabic-Indic digits (٠–٩), whatever the keyboard sends (0–9 or ۰–۹).
enum ArabicDigitsInput {
    static func normalise(_ text: String) -> String {
        String(text.map { c -> Character in
            guard let d = c.wholeNumberValue, c.isASCII || ("۰"..."۹").contains(c) else { return c }
            return Character(UnicodeScalar(0x0660 + d)!)
        })
    }

    /// The text after one edit as UIKit reports it (range in UTF-16), and where the caret goes (UTF-16 offset).
    static func edit(_ text: String, range: NSRange, replacement: String) -> (text: String, caret: Int) {
        let inserted = normalise(replacement)
        let ns = text as NSString
        guard range.location != NSNotFound, NSMaxRange(range) <= ns.length else {
            let all = normalise(text) + inserted
            return (all, (all as NSString).length)
        }
        return (ns.replacingCharacters(in: range, with: inserted), range.location + (inserted as NSString).length)
    }
}

/// A number field that shows Arabic-Indic digits. Each keystroke or paste is applied once, synchronously, in
/// shouldChangeCharactersIn: the field and the binding get the same text at the same moment, so nothing rewrites
/// the field later and no keystroke can be lost. The binding holds the Arabic-Indic text; senders use asciiDigits.
struct ArabicDigitsTextField: UIViewRepresentable {
    @Binding var text: String
    var keyboard: UIKeyboardType = .numberPad

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeUIView(context: Context) -> UITextField {
        let field = UITextField()
        field.delegate = context.coordinator
        field.keyboardType = keyboard
        let base = UIFont(name: "thmanyahsans-Regular", size: 17) ?? .systemFont(ofSize: 17)
        field.font = UIFontMetrics(forTextStyle: .body).scaledFont(for: base)
        field.adjustsFontForContentSizeCategory = true
        field.textAlignment = .left  // digits sit on the left in this right-to-left app, as before
        field.autocorrectionType = .no
        field.autocapitalizationType = .none
        field.spellCheckingType = .no
        field.tintColor = UIColor(Brand.primary)
        field.setContentHuggingPriority(.defaultLow, for: .horizontal)
        field.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        field.text = ArabicDigitsInput.normalise(text)
        return field
    }

    func updateUIView(_ field: UITextField, context: Context) {
        context.coordinator.parent = self
        let shown = ArabicDigitsInput.normalise(text)
        if field.text != shown { field.text = shown }  // only a change from outside the field (e.g. a reset)
        if field.keyboardType != keyboard { field.keyboardType = keyboard }
    }

    final class Coordinator: NSObject, UITextFieldDelegate {
        var parent: ArabicDigitsTextField
        init(_ parent: ArabicDigitsTextField) { self.parent = parent }

        func textField(_ field: UITextField, shouldChangeCharactersIn range: NSRange,
                       replacementString string: String) -> Bool {
            let result = ArabicDigitsInput.edit(field.text ?? "", range: range, replacement: string)
            field.text = result.text
            if let caret = field.position(from: field.beginningOfDocument, offset: result.caret) {
                field.selectedTextRange = field.textRange(from: caret, to: caret)
            }
            parent.text = result.text
            field.sendActions(for: .editingChanged)
            return false
        }
    }
}
