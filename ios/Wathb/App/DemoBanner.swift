import SwiftUI
import UIKit

/// The Demo build only (configuration Demo, compilation condition DEMO): «نسخة تجريبية - بيانات عرض» on every
/// screen. It sits in its own pass-through window just below the status bar, so sheets show it too. The app's own
/// window gets the same height added to its safe area (UIKit's additionalSafeAreaInsets), so the navigation bars,
/// the titles and the scroll views of every screen start below it: a SwiftUI safeAreaInset on the root view did not
/// reach the UIKit navigation bar, and the title sat under the strip.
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
        reserveSpace(in: scene)
    }

    /// The app window's root controller keeps the strip's height free at the top, for UIKit and SwiftUI alike.
    @MainActor private static func reserveSpace(in scene: UIWindowScene) {
        let app = scene.windows.first { $0 !== window && $0.rootViewController != nil } ?? scene.keyWindow
        guard let root = app?.rootViewController, root.additionalSafeAreaInsets.top < height else { return }
        root.additionalSafeAreaInsets.top += height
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

/// A page sheet is presented outside the app window's root controller, so the strip can cover its first points (about
/// ten on a large detent): this gives the presented controller the overlap as a top inset once it is on screen, and
/// nothing when the sheet sits lower (a medium detent) or outside the Demo build.
struct DemoSheetInset: UIViewControllerRepresentable {
    func makeUIViewController(context: Context) -> Controller { Controller() }
    func updateUIViewController(_ controller: Controller, context: Context) {}

    final class Controller: UIViewController {
        override func viewDidLayoutSubviews() {
            super.viewDidLayoutSubviews()
            guard DemoBanner.isOn, let window = view.window else { return }
            var sheet: UIViewController = self
            while let parent = sheet.parent { sheet = parent }  // the sheet's own hosting controller
            guard sheet.presentingViewController != nil else { return }
            let top = sheet.view.convert(CGPoint.zero, to: window).y
            let overlap = max(0, window.safeAreaInsets.top + DemoBanner.height - top)
            if abs(sheet.additionalSafeAreaInsets.top - overlap) > 0.5 { sheet.additionalSafeAreaInsets.top = overlap }
        }
    }
}

extension View {
    /// On a sheet's root: its content starts below the demo strip (nothing outside the Demo build).
    @ViewBuilder func demoSheetInset() -> some View {
        if DemoBanner.isOn { background(DemoSheetInset().frame(width: 0, height: 0)) } else { self }
    }

    /// Installs the strip and keeps its height free at the top in the Demo build (through the window's safe area,
    /// see DemoBanner); nothing in the others.
    @ViewBuilder func demoBannerSpace() -> some View {
        if DemoBanner.isOn {
            onAppear { DemoBanner.install() }
        } else {
            self
        }
    }
}
