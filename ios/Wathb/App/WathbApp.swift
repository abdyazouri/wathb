import SwiftUI

@main
struct WathbApp: App {
    init() { Theme.applyAppearance() }

    var body: some Scene {
        WindowGroup {
            RootView()
                .environment(\.layoutDirection, .rightToLeft)
                .environment(\.locale, Locale(identifier: "ar"))
                .font(.wathb(16))
                .tint(Brand.primary)
        }
    }
}

struct RootView: View {
    @State private var session = Session.shared

    var body: some View {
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
        .demoBannerSpace()
        .animation(.default, value: session.screen)
        .animation(.default, value: session.mustChangePassword)
        .animation(.default, value: session.mustAcceptConsent)
        .toast($session.homeToast)
        .task { await session.loadConfig() }
        .task(id: session.screen) { await session.checkPasswordChange() }
    }
}
