import SwiftUI
import UIKit

/// The Demo build only (configuration Demo, compilation condition DEMO): «نسخة تجريبية - بيانات عرض» on every
/// screen. It sits in its own pass-through window just below the status bar, so sheets show it too; RootView
/// keeps the same height free at the top, so it never covers a screen's content.
enum DemoBanner {
    #if DEMO
    static let isOn = true
    #else
    static let isOn = false
    #endif
    static let text = "نسخة تجريبية - بيانات عرض"
    static let height: CGFloat = 20

    @MainActor private static var window: UIWindow?

    @MainActor static func install() {
        guard isOn, window == nil,
              let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first
        else { return }
        let host = UIHostingController(rootView: Strip())
        host.view.backgroundColor = .clear
        let banner = UIWindow(windowScene: scene)
        banner.rootViewController = host
        banner.windowLevel = .alert + 1
        banner.isUserInteractionEnabled = false  // taps go to the app underneath
        banner.isHidden = false
        window = banner
    }

    private struct Strip: View {
        var body: some View {
            VStack(spacing: 0) {
                Text(DemoBanner.text)
                    .font(.wathb(12, .medium))
                    .foregroundStyle(Color(hex: 0x1B2626))
                    .frame(maxWidth: .infinity)
                    .frame(height: DemoBanner.height)
                    .background(Brand.gold)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 0)
            }
            .environment(\.layoutDirection, .rightToLeft)
        }
    }
}

extension View {
    /// Keeps DemoBanner.height free at the top in the Demo build; nothing in the others.
    @ViewBuilder func demoBannerSpace() -> some View {
        if DemoBanner.isOn {
            safeAreaInset(edge: .top, spacing: 0) { Color.clear.frame(height: DemoBanner.height) }
                .onAppear { DemoBanner.install() }
        } else {
            self
        }
    }
}
