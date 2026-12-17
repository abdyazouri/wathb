import SwiftUI

@main
struct WathbApp: App {
    init() { Theme.applyAppearance() }

    var body: some Scene {
        WindowGroup {
            Entry()
                .environment(\.layoutDirection, .rightToLeft)
                .environment(\.locale, Locale(identifier: "ar"))
                .font(.wathb(16))
                .tint(Brand.primary)
        }
    }
}

/// The app, or (Debug builds only, for the UI tests) the job form alone with no server: `-UITestJobForm`.
private struct Entry: View {
    var body: some View {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("-UITestJobForm") {
            NavigationStack { JobForm(buttonTitle: "نشر فرصة العمل") { _ in nil } }
        } else {
            RootView()
        }
        #else
        RootView()
        #endif
    }
}

struct RootView: View {
    @State private var session = Session.shared

    var body: some View {
        Group {
            if session.updateRequired {
                UpdateRequiredView(storeURL: session.appStoreURL)
            } else {
                screen
            }
        }
        .demoBannerSpace()
        .animation(.default, value: session.screen)
        .animation(.default, value: session.mustChangePassword)
        .animation(.default, value: session.mustAcceptConsent)
        .animation(.default, value: session.updateRequired)
        .toast($session.homeToast)
        .task { await session.loadConfig() }
        .task { await AppRules.refresh() }  // the business rules the screens show (backend yawmiyati/app_rules.py)
        .task(id: session.screen) { await session.checkPasswordChange() }
    }

    @ViewBuilder private var screen: some View {
        Group {
            switch session.screen {
            case .login: AuthFlow()
            case .unlock: UnlockView()
            case .home where session.mustChangePassword:
                ChangePasswordView()
            case .home where session.mustAcceptConsent:
                NavigationStack { ConsentView(forExistingAccount: true) { _ in } }
            case .home(let role):
                switch role {
                case "WORKER": WorkerTabView()
                case "BUSINESS": BusinessTabView()
                case "ADMIN": AdminTabView()
                default: OtherRoleView(role: role)
                }
            }
        }
    }
}

/// Forced update, like android's AppUpdateGate: the build (CFBundleVersion) is below app/config
/// ios_min_supported_build. The config not loading never blocks the app.
enum UpdateGate {
    static var currentBuild: Int {
        Int(Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "") ?? 0
    }

    static func required(build: Int, minimum: Int?) -> Bool {
        guard let minimum, minimum > 0 else { return false }
        return build < minimum
    }
}

struct UpdateRequiredView: View {
    let storeURL: URL?
    @Environment(\.openURL) private var openURL

    var body: some View {
        VStack(spacing: 16) {
            Text("يجب تحديث التطبيق").font(.wathb(26, .bold)).multilineTextAlignment(.center)
            Text("هذا الإصدار لم يعد مدعومًا. يرجى تحديث التطبيق للاستمرار.")
                .font(.wathb(17)).foregroundStyle(Brand.muted).multilineTextAlignment(.center)
            if let storeURL {
                Button("تحديث التطبيق") { openURL(storeURL) }.buttonStyle(PrimaryButtonStyle()).padding(.top, 8)
            } else {
                Text("حدّثه من App Store أو من الرابط الذي يرسله لك فريق وَثْب.")
                    .font(.wathb(15)).foregroundStyle(Brand.muted).multilineTextAlignment(.center)
            }
        }
        .padding(32)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Brand.background)
    }
}
