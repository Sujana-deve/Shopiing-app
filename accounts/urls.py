
from django.contrib.auth import views as auth_views
from django.urls import path
from . import views

urlpatterns = [
    path('login/', views.login_page, name='login'),
    path('register/', views.register_page, name='register'),
    path('logout/', views.logout_view, name='logout'),
    path('profile/', views.user_profile_page, name='user-profile'),
    path('activate/<str:email_token>/', views.activate_email, name='activate'),
    path(
        'resend-verification/',
        views.resend_verification,
        name='resend-verification'
    ),
]
