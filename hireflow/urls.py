from django.urls import path
from core import views as v

urlpatterns = [
    path("api/session/",v.session), path("api/jobs/",v.jobs), path("api/jobs/<int:pk>/",v.jobs),
    path("api/candidates/",v.candidates), path("api/candidates/<int:pk>/",v.candidates),
    path("api/import/",v.import_csv), path("api/documents/",v.documents),
    path("api/chat/",v.chat), path("api/proposals/<uuid:token>/",v.proposals),
]
