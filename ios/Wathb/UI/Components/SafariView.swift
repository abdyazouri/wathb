import SafariServices
import SwiftUI

/// A web page inside the app (SFSafariViewController): the donor portal opens here.
struct SafariView: UIViewControllerRepresentable {
    let url: URL

    func makeUIViewController(context: Context) -> SFSafariViewController {
        let controller = SFSafariViewController(url: url)
        controller.preferredControlTintColor = UIColor(Brand.primary)
        return controller
    }

    func updateUIViewController(_ controller: SFSafariViewController, context: Context) {}
}

enum WebPages {
    /// The donor portal on the app's own server (the demo server in the Demo build).
    static var donorPortal: URL { URL(string: "/donor/", relativeTo: APIClient.baseURL)!.absoluteURL }
}

extension URL: @retroactive Identifiable {
    public var id: String { absoluteString }
}
