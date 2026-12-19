import CoreImage.CIFilterBuiltins
import SwiftUI

/// What the server sends for paying through a provider (backend wages/payments/collect.py): the app only draws it, so
/// a provider (Jawwal Pay through Phoenix) is added with server changes only.
struct ServerCard: Decodable, Hashable {
    struct Line: Decodable, Hashable { let label: String; let value: String; var copy: String? = nil }
    struct Link: Decodable, Hashable { let label: String; let url: String }
    let title: String
    var statusDisplay: String? = nil
    let lines: [Line]
    var qr: String? = nil
    var note: String? = nil
    var button: Link? = nil
    var refreshLabel: String? = nil
}

/// A button the server offers (a single or batch payout through the provider), with its confirmation. One with a
/// `code` is Jawwal Pay's transfer code for one payout (PayoutDial): the app opens `url` in the dialer (none on the demo
/// service, which sends `note` instead) and never posts it.
struct ServerAction: Decodable, Hashable, Identifiable {
    let key: String
    let label: String
    var confirm: String? = nil
    var style: String? = nil
    var url: String? = nil
    var code: String? = nil
    var note: String? = nil
    var id: String { key }
}

struct ServerActionResult: Decodable { let message: String }

struct ServerCardView: View {
    let card: ServerCard
    var onRefresh: (() async -> Void)? = nil
    @State private var toast: String?
    @Environment(\.openURL) private var openURL

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(card.title).font(.wathb(16, .bold))
                Spacer()
                if let status = card.statusDisplay, !status.isEmpty { StatusBadge(text: status, color: Brand.secondary) }
            }
            ForEach(card.lines, id: \.self) { line in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(line.label).font(.wathb(12)).foregroundStyle(Brand.muted)
                        Text(line.value).font(.wathb(17, .medium))
                    }
                    Spacer()
                    if let copy = line.copy, !copy.isEmpty {
                        Button {
                            UIPasteboard.general.string = copy
                            toast = "نُسخ: \(copy)"
                        } label: { Image(systemName: "doc.on.doc") }
                        .accessibilityLabel("نسخ \(line.label)")
                    }
                }
            }
            if let qr = card.qr, !qr.isEmpty, let image = Self.qrImage(qr) {
                Image(uiImage: image).interpolation(.none).resizable().scaledToFit()
                    .frame(width: 160, height: 160).frame(maxWidth: .infinity)
                    .accessibilityLabel("رمز QR للدفع")
            }
            if let note = card.note, !note.isEmpty { Text(note).font(.wathb(12)).foregroundStyle(Brand.muted) }
            if let link = card.button, let url = URL(string: link.url) {
                Button(link.label) { openURL(url) }.buttonStyle(PrimaryButtonStyle())
            }
            if let label = card.refreshLabel, let onRefresh {
                Button(label) { Task { await onRefresh() } }.buttonStyle(OutlineButtonStyle())
            }
        }
        .card()
        .toast($toast)
    }

    static func qrImage(_ text: String) -> UIImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        guard let output = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 8, y: 8)),
              let cg = CIContext().createCGImage(output, from: output.extent) else { return nil }
        return UIImage(cgImage: cg)
    }
}
