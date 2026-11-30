from django.db import models
import uuid
class BaseModel(models.Model):
    uid = models.UUIDField(primary_key=True,editable = False,default = uuid.uuid4)
    created_at = models.DateTimeField(auto_now_add=True)   # set once, when created
    updated_at = models.DateTimeField(auto_now=True)       # updated on every save

    class Meta:
        abstract = True