import csv, io, json
from datetime import timedelta
from functools import wraps
from pathlib import Path
from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.db.models import F
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import ensure_csrf_cookie
from pypdf import PdfReader
from .agent import chunks,execute
from .data import clean_name,candidate_fields,import_candidates
from .models import Candidate,Document,Job,Proposal,STAGES

def error(message,status=400):
    return JsonResponse({"error":message},status=status)

def body(request):
    if len(request.body)>48_000: raise ValueError("Request too large")
    try: b=json.loads(request.body)
    except (ValueError, UnicodeError): raise ValueError("Expected valid JSON")
    if not isinstance(b,dict): raise ValueError("Expected a JSON object")
    return b

def can_write(user):
    return user.is_active and (user.is_superuser or user.groups.filter(name="Recruiter").exists())

def auth_payload(user):
    return {"user":user.username if user.is_authenticated else None,"can_write":user.is_authenticated and can_write(user)}

def api(*methods, write=True):
    def decorate(fn):
        @wraps(fn)
        def view(request,*a,**kw):
            if request.method not in methods: return error("Method not allowed",405)
            if not request.user.is_authenticated: return error("Sign in first",401)
            if write and request.method!="GET" and not can_write(request.user):
                return error("Recruiter access required",403)
            try: return fn(request,*a,**kw)
            except ValueError as e: return error(str(e))
            except ProtectedError: return error("Remove or reassign linked candidates first",409)
            except IntegrityError: return error("A record already uses that title or email",409)
        return view
    return decorate

@ensure_csrf_cookie
def session(request):
    if request.method=="GET": return JsonResponse(auth_payload(request.user))
    if request.method=="DELETE":
        logout(request)
        return JsonResponse(auth_payload(request.user))
    if request.method!="POST": return error("Method not allowed",405)
    try: b=body(request)
    except ValueError as e: return error(str(e))
    un, pw=b.get("username"),b.get("password")
    if not isinstance(un,str) or not isinstance(pw,str) or len(un)>150 or len(pw)>500: return error("Invalid credentials",400)
    user=authenticate(request,username=un,password=pw)
    if user is None: return error("Invalid credentials",401)
    login(request,user)
    return JsonResponse(auth_payload(user))

def job_data(j):
    return {"id":j.id,"title":j.title,"description":j.description,"active":j.active}

def candidate_data(c):
    return {"id":c.id,"name":c.name,"email":c.email,"job":c.job_id,"job_title":c.job.title,"stage":c.stage,"available":c.available.isoformat(),"version":c.version}

@api("GET","POST","PATCH","DELETE")
def jobs(request,pk=None):
    if request.method=="GET" and pk is None:
        return JsonResponse({"jobs":[job_data(j) for j in Job.objects.order_by("title")]})
    obj=Job.objects.filter(pk=pk).first() if pk else None
    if pk and obj is None: return error("Job not found",404)
    if request.method=="GET": return JsonResponse(job_data(obj))
    if request.method=="DELETE" and obj:
        obj.delete(); return JsonResponse({"ok":True})
    if (request.method=="POST")!=(pk is None): return error("Method not allowed",405)
    b=body(request)
    title=clean_name(b.get("title",obj.title if obj else ""),120)
    description=b.get("description",obj.description if obj else "")
    active=b.get("active",obj.active if obj else True)
    if not isinstance(description,str) or len(description)>4000 or type(active) is not bool:
        raise ValueError("Description must be text up to 4,000 characters; active must be true or false")
    if obj:
        obj.title,obj.description,obj.active=title,description.strip(),active
        obj.save()
    else:
        obj=Job.objects.create(title=title,description=description.strip(),active=active)
    return JsonResponse(job_data(obj),status=201 if request.method=="POST" else 200)

@api("GET","POST","PATCH","DELETE")
def candidates(request,pk=None):
    rows=Candidate.objects.select_related("job")
    if request.method=="GET" and pk is None:
        return JsonResponse({"candidates":[candidate_data(c) for c in rows.order_by("name","id")],"stages":STAGES})
    obj=rows.filter(pk=pk).first() if pk else None
    if pk and not obj: return error("Candidate not found",404)
    if request.method=="GET": return JsonResponse(candidate_data(obj))
    if request.method=="DELETE" and obj:
        obj.delete(); return JsonResponse({"ok":True})
    if (request.method=="POST")!=(pk is None): return error("Method not allowed",405)
    b=body(request)
    job_id=b.get("job",obj.job_id if obj else None)
    if type(job_id) is not int or not Job.objects.filter(pk=job_id).exists():
        raise ValueError("Choose an existing job")
    fields=candidate_fields((candidate_data(obj) if obj else {})|b)
    if not obj:
        obj=Candidate.objects.create(job_id=job_id,**fields)
    else:
        version=b.get("version",obj.version)
        if type(version) is not int or not Candidate.objects.filter(pk=pk,version=version).update(job_id=job_id,version=F("version")+1,**fields):
            return error("Candidate changed; reload and try again",409)
        obj=rows.get(pk=pk)
    return JsonResponse(candidate_data(obj),status=201 if request.method=="POST" else 200)

@api("POST")
def import_csv(request):
    upload=request.FILES.get("file")
    try: pk=int(request.POST.get("job",""))
    except ValueError: raise ValueError("Choose a job")
    job=Job.objects.filter(pk=pk).first()
    if not job: return error("Job not found",404)
    if not upload or upload.size>512_000: raise ValueError("Choose a UTF-8 CSV under 500 KB")
    try:
        report=import_candidates(upload.read().decode("utf-8-sig"),job)
    except (UnicodeDecodeError,csv.Error) as e:
        return error("Malformed UTF-8 CSV")
    return JsonResponse(report)

@api("GET","POST")
def documents(request):
    if request.method=="GET":
        return JsonResponse({"documents":[{"id":d.id,"title":d.title,"excerpts":len(d.chunks)} for d in Document.objects.order_by("-id")]})
    f=request.FILES.get("file")
    if not f or f.size>1_500_000: raise ValueError("Choose a TXT, Markdown, or text PDF below 1.5 MB")
    kind=Path(f.name).suffix.lower(); raw=f.read()
    if kind not in {".txt",".md",".pdf"}: raise ValueError("Unsupported document format")
    try:
        if kind==".pdf":
            reader=PdfReader(io.BytesIO(raw))
            if reader.is_encrypted or len(reader.pages)>20:
                raise ValueError("Use an unencrypted text PDF with up to 20 pages")
            copy="\n\n".join(page.extract_text() or "" for page in reader.pages)
        else:
            copy=raw.decode("utf-8-sig")
    except ValueError: raise
    except Exception: raise ValueError("Could not read this document")
    if len(copy)>100_000: raise ValueError("Document has too much text")
    result=chunks(copy)
    if not result: raise ValueError("No text found; scanned PDF OCR is not supported")
    doc=Document.objects.create(title=Path(f.name).name[:150],chunks=result)
    return JsonResponse({"id":doc.id,"title":doc.title,"excerpts":len(result)},status=201)

@api("POST",write=False)
def chat(request):
    q=body(request).get("question")
    if not isinstance(q,str) or not q.strip() or len(q)>800: raise ValueError("Enter a question of 1–800 characters")
    return JsonResponse(execute(q.strip(),request.user,can_write(request.user)))

@api("POST")
def proposals(request,token):
    decision=body(request).get("decision")
    if decision not in ("confirm","cancel"): raise ValueError("Use confirm or cancel")
    proposal=Proposal.objects.filter(token=token,actor=request.user).first()
    if not proposal: return error("Proposal not found",404)
    if proposal.state!="pending": return error("Proposal already used",409)
    if timezone.now()-proposal.created>timedelta(minutes=10): return error("Proposal expired",409)
    with transaction.atomic():
        # Claim the one-time token first using a conditional update. SQLite serializes writers.
        locked=Proposal.objects.filter(pk=proposal.pk,actor=request.user,state="pending").update(state="cancelled" if decision=="cancel" else "confirmed")
        if locked!=1: return error("Proposal already used",409)
        if decision=="cancel": return JsonResponse({"state":"cancelled"})
        updated=Candidate.objects.filter(pk=proposal.candidate_id,version=proposal.expected_version,stage=proposal.old_stage).update(stage=proposal.new_stage,version=F("version")+1)
        if updated!=1:
            Proposal.objects.filter(pk=proposal.pk).update(state="stale")
            return error("The candidate changed. Ask for a new proposal.",409)
    return JsonResponse({"state":"confirmed","candidate_id":proposal.candidate_id,"stage":proposal.new_stage})
