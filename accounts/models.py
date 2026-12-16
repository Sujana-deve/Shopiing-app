from django.db import models
from django.contrib.auth.models import User
from base.models import BaseModel
from django.db.models.signals import post_save
from django.dispatch import receiver
import logging
import uuid
from templates.base.emails import send_account_activation_email

logger = logging.getLogger(__name__)


# Create your models here.
class profile(BaseModel):
    user = models.OneToOneField(User,on_delete=models.CASCADE,related_name="profile")
    is_email_verified = models.BooleanField(default=False)
    email_token = models.CharField(max_length=100,null=True,blank = True)
    profile_image = models.ImageField(upload_to="profile")


@receiver(post_save, sender=User)
def create_profile_and_send_token(sender, instance, created, **kwargs):
    if not created:
        return
    token = str(uuid.uuid4())                       # create the token FIRST
    profile.objects.create(
        user=instance,                              # field name is lowercase "user"
        email_token=token,
        is_email_verified=instance.is_superuser,    # admins do not need email verification
    )
    try:
        send_account_activation_email(instance.email, token)
    except Exception:
        logger.exception("Could not send activation email to %s", instance.email)

#this file includes the profile model, which extends the built-in User model with additional fields for email verification and profile image. It also contains a signal receiver that creates a profile and sends an activation email when a new user is created.