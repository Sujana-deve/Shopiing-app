from django.conf import settings
from django.core.mail import send_mail


def send_account_activation_email(email, email_token):
    subject = "Verify your FashionHub account"
    link = f"{settings.SITE_URL}/accounts/activate/{email_token}"
    message = f"Hi,\n\nClick the link below to activate your account:\n{link}"
    send_mail(subject, message, settings.EMAIL_HOST_USER, [email])