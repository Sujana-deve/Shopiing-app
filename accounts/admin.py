from django.contrib import admin

# Register your models here
from .models import profile
admin.site.register(profile)

#this file registers the profile model with the Django admin site, allowing administrators to manage user profiles through the admin interface.

