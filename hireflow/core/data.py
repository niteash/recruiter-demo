import csv, io, re
from datetime import date, timedelta
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from .models import Candidate, Job, STAGES

def clean_name(value, limit):
    if not isinstance(value, str):
        raise ValueError("Expected text")
    value = " ".join(value.split())
    if not value or len(value)>limit:
        raise ValueError(f"Text must contain 1–{limit} characters")
    return value

def candidate_fields(row):
    if not isinstance(row,dict):
        raise ValueError("Expected a record")
    name=clean_name(row.get("name",""),100)
    email=clean_name(row.get("email",""),254).lower()
    try:
        validate_email(email)
    except ValidationError:
        raise ValueError("Invalid email")
    raw=" ".join(str(row.get("stage") or "Applied").lower().replace("_"," ").split())
    aliases={s.lower():s for s in STAGES}|{"new":"Applied","screen":"Screening","interviewing":"Interview","offered":"Offer","declined":"Rejected"}
    if raw not in aliases:
        raise ValueError("Unknown hiring stage")
    try:
        available=date.fromisoformat(str(row.get("available","")))
    except ValueError:
        raise ValueError("Availability must be YYYY-MM-DD")
    return {"name":name,"email":email,"stage":aliases[raw],"available":available}

def import_candidates(raw,job):
    reader=csv.reader(io.StringIO(raw,newline=""),strict=True)
    try:
        columns=["_".join(x.strip().casefold().split()) for x in next(reader)]
    except StopIteration:
        raise ValueError("CSV is empty")
    aliases={"full_name":"name","candidate_name":"name","email_address":"email","start_date":"available","available_date":"available","status":"stage"}
    columns=[aliases.get(x,x) for x in columns]
    if not {"name","email","available"}<=set(columns) or len(set(columns))!=len(columns):
        raise ValueError("CSV needs unique name, email and available columns; stage is optional")
    report={"created":0,"duplicates":0,"errors":[]}
    parsed=[]
    for number, cells in enumerate(reader,2):
        if number>501: raise ValueError("CSV is limited to 500 records")
        if not any(c.strip() for c in cells): continue
        try:
            if len(cells)!=len(columns): raise ValueError("Column count differs from header")
            parsed.append((number,candidate_fields(dict(zip(columns,cells)))))
        except ValueError as e:
            report["errors"].append({"row":number,"error":str(e)})
    # Parse completely before writes; a malformed file cannot partially import.
    for number, fields in parsed:
        try:
            with transaction.atomic():
                Candidate.objects.create(job=job, **fields)
        except IntegrityError:
            report["duplicates"]+=1
        else:
            report["created"]+=1
    return report

def ready_candidates(days, job_id=None):
    # Already-available candidates qualify; closed hiring outcomes do not.
    deadline=date.today()+timedelta(days=days)
    qs=Candidate.objects.filter(available__lte=deadline,job__active=True).exclude(stage__in=["Rejected","Hired"])
    if job_id is not None:
        qs=qs.filter(job_id=job_id)
    return list(qs.select_related("job").order_by("available","id")[:8])
