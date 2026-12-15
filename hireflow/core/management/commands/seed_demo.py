import os
from datetime import date,timedelta
from django.contrib.auth.models import Group,User
from django.core.management.base import BaseCommand
from core.agent import chunks
from core.models import Candidate,Document,Job
from django.conf import settings

class Command(BaseCommand):
    help="Seed fictional data and local-only demo users. Existing records and passwords are not reset."
    def handle(self,*args,**options):
        if not settings.DEBUG:
            raise RuntimeError("Demo seeding is disabled when DJANGO_DEBUG=0")
        group,_=Group.objects.get_or_create(name="Recruiter")
        for name,secret in [("recruiter",os.getenv("DEMO_RECRUITER_PASSWORD","Recruiter-demo-2027!")),("viewer",os.getenv("DEMO_VIEWER_PASSWORD","Viewer-demo-2027!"))]:
            u,created=User.objects.get_or_create(username=name)
            if created:
                u.set_password(secret)
                u.save()
            if name=="recruiter": u.groups.add(group)
        j,_=Job.objects.get_or_create(title="Frontend Engineer",defaults={"description":"Build accessible hiring workflows in React."})
        Job.objects.get_or_create(title="Backend Engineer",defaults={"description":"Develop application APIs and reporting."})
        for name,email,stage,days in [("Asha Rao","asha@example.test","Screening",4),("Dev Shah","dev@example.test","Applied",10),("Mira Singh","mira@example.test","Interview",24)]:
            Candidate.objects.get_or_create(email=email,defaults={"name":name,"stage":stage,"job":j,"available":date.today()+timedelta(days=days)})
        policy=(settings.BASE_DIR/"samples"/"interview-policy.md").read_text()
        Document.objects.get_or_create(title="interview-policy.md",defaults={"chunks":chunks(policy)})
        self.stdout.write(self.style.SUCCESS("Seeded local demo. See README for login details."))
