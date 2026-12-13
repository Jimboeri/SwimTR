from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.contrib.auth.models import Group

from .models import User

admin.site.register(User, UserAdmin)

# SwimTR uses its own swim groups, not Django's permission groups.
admin.site.unregister(Group)
