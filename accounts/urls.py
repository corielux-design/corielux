from django.urls import path

from . import views


app_name = "accounts"


urlpatterns = [
    path("login/", views.login_view, name="login"),
    path("signup/", views.signup_view, name="signup"),
    path("logout/", views.logout_view, name="logout"),
    path("policy/", views.policy_view, name="policy"),
    path("account/", views.account_view, name="account"),
    path("account/update/", views.update_profile, name="update_profile"),
    path("referral/", views.referral_view, name="referral"),
]
