import uuid
from django.conf import settings
from django.db import models
from django.utils import timezone

STAGES = ["Applied", "Screening", "Interview", "Offer", "Hired", "Rejected"]

class Job(models.Model):
    title = models.CharField(max_length=120, unique=True)
    description = models.TextField(blank=True)
    active = models.BooleanField(default=True)

class Candidate(models.Model):
    job = models.ForeignKey(Job, on_delete=models.PROTECT, related_name="candidates")
    name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    stage = models.CharField(max_length=20, default="Applied")
    available = models.DateField()
    version = models.PositiveIntegerField(default=1)

class Document(models.Model):
    title = models.CharField(max_length=150)
    # Plain text only; uploaded bytes are not served or retained.
    chunks = models.JSONField(default=list)
    created = models.DateTimeField(auto_now_add=True)

class Proposal(models.Model):
    token = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    candidate = models.ForeignKey(Candidate, on_delete=models.CASCADE)
    old_stage = models.CharField(max_length=20)
    new_stage = models.CharField(max_length=20)
    expected_version = models.PositiveIntegerField()
    created = models.DateTimeField(default=timezone.now)
    state = models.CharField(max_length=16, default="pending")
