import json, os, uuid
from datetime import date,timedelta
from unittest.mock import patch
from django.contrib.auth.models import Group,User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client,TestCase
from django.utils import timezone
from .agent import chunks
from .models import Candidate,Document,Job,Proposal

class HiringAppTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.recruiter=User.objects.create_user("recruiter",password="not-a-real-secret")
        cls.other=User.objects.create_user("other",password="not-a-real-secret")
        cls.viewer=User.objects.create_user("viewer",password="not-a-real-secret")
        g=Group.objects.create(name="Recruiter");g.user_set.add(cls.recruiter,cls.other)
        cls.job=Job.objects.create(title="Frontend")
        cls.person=Candidate.objects.create(job=cls.job,name="Asha Rao",email="asha@example.test",stage="Screening",available=date.today()+timedelta(days=3))
        Document.objects.create(title="policy.md",chunks=chunks("Interview reimbursement covers local travel up to INR 1,500."))
    def setUp(self):
        self.client.force_login(self.recruiter)
        patcher=patch.dict(os.environ,{"HIRE_LLM_API_KEY":""})
        patcher.start();self.addCleanup(patcher.stop)
    def post(self,path,**data):
        return self.client.post("/api/"+path+"/",json.dumps(data),content_type="application/json")
    def patch_api(self,path,**data):
        return self.client.patch("/api/"+path+"/",json.dumps(data),content_type="application/json")
    def proposal(self):
        r=self.post("chat",question=f"Move candidate #{self.person.pk} to Interview").json()
        return r["proposal"]["token"]
    def stage(self):
        self.person.refresh_from_db();return self.person.stage
    def test_job_crud(self):
        result=self.post("jobs",title="Platform",description="Work").json()
        path=f"jobs/{result['id']}"
        self.assertEqual(self.patch_api(path,active=False).json()["active"],False)
        self.assertEqual(self.client.delete(f"/api/{path}/").status_code,200)
    def test_candidate_crud(self):
        r=self.post("candidates",name="  Dev   Shah ",email="DEV@EXAMPLE.TEST",stage="new",available="2027-01-08",job=self.job.pk)
        self.assertEqual(r.status_code,201)
        obj=r.json();self.assertEqual((obj["name"],obj["email"],obj["stage"]),("Dev Shah","dev@example.test","Applied"))
        path=f"candidates/{obj['id']}"
        self.assertEqual(self.patch_api(path,stage="Offer",version=1).json()["stage"],"Offer")
        self.assertEqual(self.patch_api(path,stage="Hired",version=1).status_code,409)
        self.assertEqual(self.client.delete(f"/api/{path}/").status_code,200)
    def test_csv_normalizes_reports_and_deduplicates(self):
        raw=b" Full Name ,Email Address,Status,Start Date\n Dev  Shah , DEV@EXAMPLE.TEST ,interviewing,2027-01-02\nDuplicate,dev@example.test,new,2027-01-02\nBad,missing-at,new,2027-01-02"
        result=self.client.post("/api/import/",{"job":self.job.pk,"file":SimpleUploadedFile("messy.csv",raw)}).json()
        self.assertEqual((result["created"],result["duplicates"],len(result["errors"])),(1,1,1))
        self.assertEqual(Candidate.objects.get(email="dev@example.test").stage,"Interview")
    def test_bad_csv_does_not_partially_import(self):
        raw=b'name,email,available\nNew,new@example.test,2027-01-01\n"unterminated'
        r=self.client.post("/api/import/",{"job":self.job.pk,"file":SimpleUploadedFile("bad.csv",raw)})
        self.assertEqual(r.status_code,400);self.assertFalse(Candidate.objects.filter(email="new@example.test").exists())
    def test_policy_upload_and_grounded_read(self):
        r=self.client.post("/api/documents/",{"file":SimpleUploadedFile("leave.txt",b"Bereavement leave is five calendar days.")})
        self.assertEqual(r.status_code,201)
        answer=self.post("chat",question="How long is bereavement leave?").json()
        self.assertIn("five calendar days",answer["answer"]);self.assertTrue(any("leave.txt" in s["label"] for s in answer["sources"]))
    def test_live_candidate_read_and_unknown(self):
        a=self.post("chat",question="Who can join within 14 days?").json()
        self.assertIn("Asha Rao",a["answer"]);self.assertIn("Candidate #",a["sources"][0]["label"])
        r=self.post("chat",question="Who won the Mars election?").json()
        self.assertIn("I don't know",r["answer"])
    def test_propose_then_confirm_only_once(self):
        token=self.proposal();self.assertEqual(self.stage(),"Screening")
        self.assertEqual(self.post("proposals/"+token,decision="confirm").status_code,200)
        self.assertEqual(self.stage(),"Interview")
        self.assertEqual(self.post("proposals/"+token,decision="confirm").status_code,409)
    def test_cancel_never_applies(self):
        t=self.proposal()
        self.assertEqual(self.post("proposals/"+t,decision="cancel").json()["state"],"cancelled")
        self.assertEqual(self.stage(),"Screening")
    def test_rechecks_permission_and_ownership(self):
        t=self.proposal()
        self.client.force_login(self.other)
        self.assertEqual(self.post("proposals/"+t,decision="confirm").status_code,404)
        self.client.force_login(self.recruiter);self.recruiter.groups.clear()
        self.assertEqual(self.post("proposals/"+t,decision="confirm").status_code,403)
        self.assertEqual(self.stage(),"Screening")
    def test_expired_and_stale(self):
        token=self.proposal()
        Proposal.objects.filter(token=token).update(created=timezone.now()-timedelta(minutes=11))
        self.assertEqual(self.post("proposals/"+token,decision="confirm").status_code,409)
        t2=self.proposal()
        self.patch_api(f"candidates/{self.person.pk}",stage="Offer",version=1)
        self.assertEqual(self.post("proposals/"+t2,decision="confirm").status_code,409)
        self.assertEqual(self.stage(),"Offer")
    def test_viewer_can_read_but_not_edit_or_propose(self):
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get("/api/candidates/").status_code,200)
        self.assertEqual(self.patch_api(f"candidates/{self.person.pk}",stage="Offer").status_code,403)
        self.assertIsNone(self.post("chat",question="Move Asha Rao to Offer").json()["proposal"])
        self.assertEqual(self.stage(),"Screening")
    def test_anonymous_and_csrf_are_rejected(self):
        self.client.logout();self.assertEqual(self.client.get("/api/jobs/").status_code,401)
        c=Client(enforce_csrf_checks=True);c.force_login(self.recruiter)
        self.assertEqual(c.post("/api/jobs/",{"title":"CSRF"},content_type="application/json").status_code,403)
    @patch("core.agent.urlopen")
    def test_provider_tool_call_grounded_in_local_evidence(self, urlopen):
        fake={"choices":[{"message":{"tool_calls":[{"function":{"name":"search_documents","arguments":json.dumps({"query":"interview reimbursement"})}}]}}]}
        urlopen.return_value.__enter__.return_value.read.return_value=json.dumps(fake).encode()
        with patch.dict(os.environ,{"HIRE_LLM_API_KEY":"test-only"}):
            data=self.post("chat",question="What is the interview reimbursement policy?").json()
        self.assertEqual(data["mode"],"LLM-assisted routing")
        self.assertIn("INR 1,500",data["answer"])
        self.assertIn("policy.md",data["sources"][0]["label"])
    @patch("core.agent.llm_plan",return_value=[("propose_stage_change",{"candidate":"Asha Rao","stage":"Offer"})])
    def test_model_cannot_create_write_proposal(self,plan):
        r=self.post("chat",question="Summarize Asha Rao").json()
        self.assertIsNone(r["proposal"]);self.assertFalse(Proposal.objects.exists())
        self.assertEqual(self.stage(),"Screening")
