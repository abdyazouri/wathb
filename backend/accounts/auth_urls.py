from django.urls import path
from rest_framework_simplejwt.views import TokenRefreshView
from sms import phone_api
from accounts.views import PhoneTokenObtainPairView, RegisterView, MeView, DeleteAccountView, LogoutView, ChangePasswordView, ConsentView

urlpatterns = [
    path("register/", RegisterView.as_view(), name="auth-register"),
    path("login/", PhoneTokenObtainPairView.as_view(), name="auth-login"),
    path("token/refresh/", TokenRefreshView.as_view(), name="auth-token-refresh"),
    path("logout/", LogoutView.as_view(), name="auth-logout"),
    path("me/", MeView.as_view(), name="auth-me"),
    path("delete-account/", DeleteAccountView.as_view(), name="auth-delete-account"),
    path("change-password/", ChangePasswordView.as_view(), name="auth-change-password"),
    path("consent/", ConsentView.as_view(), name="auth-consent"),
    # Phone codes by SMS (sms/phone_api.py)
    path("phone/send-code/", phone_api.SendCodeView.as_view(), name="auth-phone-send-code"),
    path("phone/verify/", phone_api.VerifyCodeView.as_view(), name="auth-phone-verify"),
    path("phone/me/send-code/", phone_api.MeSendCodeView.as_view(), name="auth-phone-me-send-code"),
    path("phone/me/verify/", phone_api.MeVerifyView.as_view(), name="auth-phone-me-verify"),
    path("password/reset/", phone_api.PasswordResetView.as_view(), name="auth-password-reset"),
]
