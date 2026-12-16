import logging

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from orders.models import Order
from templates.base.emails import send_account_activation_email
from .models import profile

logger = logging.getLogger(__name__)


def login_page(request):
    if request.user.is_authenticated:
        return redirect('index')

    if request.method == 'POST':
        email    = request.POST.get('email', '').strip().lower()
        password = request.POST.get('password', '')

        if not email or not password:
            messages.error(request, "Both fields are required.")
            return redirect(request.get_full_path())

        user = authenticate(request, username=email, password=password)

        # Same message for "no such email" and "wrong password": don't leak which emails exist.
        if user is None:
            messages.error(request, "Incorrect email or password.")
            return redirect(request.get_full_path())

        user_profile = profile.objects.filter(user=user).first()
        if user_profile and not user_profile.is_email_verified:
            messages.warning(request, "Please verify your email before logging in. Check your inbox.")
            return redirect(request.get_full_path())

        login(request, user)
        messages.success(request, f"Welcome back, {user.first_name}!")

        next_url = request.GET.get('next', '')
        if next_url and url_has_allowed_host_and_scheme(
            next_url,
            allowed_hosts={request.get_host()},
            require_https=request.is_secure(),
        ):
            return redirect(next_url)
        return redirect('index')

    return render(request, 'accounts/login.html')


def register_page(request):
    if request.user.is_authenticated:
        return redirect('index')

    if request.method == 'POST':
        first_name       = request.POST.get('first_name', '').strip()
        last_name        = request.POST.get('last_name', '').strip()
        email            = request.POST.get('email', '').strip().lower()
        password         = request.POST.get('password', '')
        confirm_password = request.POST.get('confirm_password', '')

        if not all([first_name, last_name, email, password]):
            messages.error(request, "All fields are required.")
            return HttpResponseRedirect(request.path_info)

        try:
            validate_email(email)
        except ValidationError:
            messages.error(request, "Enter a valid email address.")
            return HttpResponseRedirect(request.path_info)

        if password != confirm_password:
            messages.error(request, "Passwords do not match.")
            return HttpResponseRedirect(request.path_info)

        # Runs the validators from settings.AUTH_PASSWORD_VALIDATORS
        candidate = User(username=email, email=email, first_name=first_name, last_name=last_name)
        try:
            validate_password(password, candidate)
        except ValidationError as exc:
            messages.error(request, " ".join(exc.messages))
            return HttpResponseRedirect(request.path_info)

        if User.objects.filter(username=email).exists():
            messages.warning(request, "An account with this email already exists.")
            return HttpResponseRedirect(request.path_info)

        User.objects.create_user(
            username=email,
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name,
        )

        messages.success(request, "Account created! Please check your email to verify your account.")
        return redirect('login')

    return render(request, 'accounts/register.html')


def activate_email(request, email_token):
    try:
        user_profile = profile.objects.get(email_token=email_token)
        if user_profile.is_email_verified:
            messages.info(request, "Your email is already verified. Please log in.")
            return redirect('login')

        user_profile.is_email_verified = True
        user_profile.save()
        messages.success(request, "Email verified successfully! You can now log in.")
        return redirect('login')

    except profile.DoesNotExist:
        return HttpResponse(
            "<h2>Invalid or expired activation link.</h2>"
            "<a href='/'>Return Home</a>",
            status=400
        )


@require_POST
def resend_verification(request):
    email = request.POST.get('email', '').strip().lower()
    user_profile = profile.objects.filter(
        user__username=email, is_email_verified=False
    ).select_related('user').first()

    if user_profile and user_profile.email_token:
        try:
            send_account_activation_email(user_profile.user.email, user_profile.email_token)
        except Exception:
            logger.exception("Could not resend activation email to %s", email)

    # Same reply whether or not the account exists.
    messages.info(request, "If that account exists and is not verified, a new link has been sent.")
    return redirect('login')


@login_required(login_url='login')
def user_profile_page(request):
    user_profile, _ = profile.objects.get_or_create(user=request.user)

    if request.method == 'POST':
        profile_image = request.FILES.get('profile_image')
        if profile_image:
            user_profile.profile_image = profile_image
            user_profile.save()
            messages.success(request, "Profile picture updated!")

        first_name = request.POST.get('first_name', '').strip()
        last_name  = request.POST.get('last_name', '').strip()
        if first_name:
            request.user.first_name = first_name
        if last_name:
            request.user.last_name = last_name
        request.user.save()
        messages.success(request, "Profile updated successfully.")
        return redirect('user-profile')

    orders = Order.objects.filter(
        user=request.user
    ).prefetch_related('items__product').order_by('-created_at')

    return render(request, 'accounts/profile.html', {
        'user_profile': user_profile,
        'orders':       orders,
    })


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You've been logged out.")
    return redirect('index')

#this file includes the views for user authentication, registration, email verification, profile management, and logout functionality. It handles user login, registration with email validation and password checks, email activation, resending verification emails, updating user profiles, and logging out users.