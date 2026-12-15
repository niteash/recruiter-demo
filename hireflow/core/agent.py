"""Bounded tool planner. The model never receives database handles or executes writes."""
import json, os, re
from datetime import timedelta
from urllib.request import Request, urlopen
from django.utils import timezone
from .data import ready_candidates
from .models import Candidate, Document, Proposal, STAGES

UNKNOWN = "I don't know based on the candidate records and uploaded documents."
STOP = set("a an and are as at be by can do does for from how i in is it me of on or our policy say says show tell that the this to was what when where which who will with would you your document".split())
SYN = {"eligibility":"eligible","days":"day","referrals":"referral","interviews":"interview","candidates":"candidate","weekends":"weekend"}
SCHEMAS = [
    ("candidate_availability","Find candidates able to join within a number of calendar days.",{"days":{"type":"integer","minimum":0,"maximum":365}},["days"]),
    ("find_candidate","Read exactly a candidate ID, email or full name.",{"query":{"type":"string"}},["query"]),
    ("search_documents","Find exact source excerpts from uploaded policies.",{"query":{"type":"string"}},["query"]),
    ("propose_stage_change","Propose, never apply, a candidate stage change when explicitly requested.",{"candidate":{"type":"string"},"stage":{"type":"string","enum":STAGES}},["candidate","stage"]),
]
TOOLS=[{"type":"function","function":{"name":n,"description":d,"parameters":{"type":"object","properties":p,"required":r,"additionalProperties":False}}} for n,d,p,r in SCHEMAS]

def tokens(text):
    return {SYN.get(w,w) for w in re.findall(r"[a-z0-9]+",text.lower()) if w not in STOP and len(w)>1}

def chunks(text):
    # Stable paragraph-sized excerpts, including outsize paragraphs.
    text=text.replace("\r\n","\n")
    arr=[]
    for part in re.split(r"\n\s*\n",text):
        s=" ".join(part.split())
        while len(s)>750:
            cut=s.rfind(" ",0,751)
            cut=cut if cut>=400 else 750
            arr.append(s[:cut]); s=s[cut:].lstrip()
        if s: arr.append(s)
    return arr[:150]

def search_documents(query):
    terms=tokens(query)
    if not terms: return []
    matches=[]
    for doc in Document.objects.order_by("-id")[:60]:
        for i,excerpt in enumerate(doc.chunks,1):
            overlap=terms & tokens(excerpt)
            # Evidence lookup is intentionally conservative for multi-term questions.
            if not overlap or len(overlap)<min(2,len(terms)): continue
            matches.append((len(overlap),doc.id,i,doc.title,excerpt))
    return sorted(matches,key=lambda r:(-r[0],r[1],r[2]))[:3]

def candidate_lookup(target):
    target=target.strip().strip('"`')
    if re.fullmatch(r"(?i)(?:candidate\s*)?#?\d+",target):
        return Candidate.objects.filter(pk=int(re.search(r"\d+",target)[0])).select_related("job").first()
    qs=Candidate.objects.filter(email__iexact=target) if "@" in target else Candidate.objects.filter(name__iexact=target)
    got=list(qs.select_related("job")[:2])
    return got[0] if len(got)==1 else None

CHANGE=re.compile(r"^(?:please\s+)?(?:move|set|change|update)\s+(.+?)\s+to\s+(applied|screening|interview|offer|hired|rejected)[.!]?$",re.I)

def default_plan(q):
    if m:=CHANGE.fullmatch(q):
        return [("propose_stage_change",{"candidate":m[1],"stage":m[2].title()})]
    plan=[]
    if re.search(r"\b(join|available|availability|start soon|notice period)\b",q,re.I):
        days=re.search(r"(\d+)\s*(days?|weeks?)",q,re.I)
        n=int(days[1])*(7 if days[2].lower().startswith("week") else 1) if days else 14
        plan.append(("candidate_availability",{"days":min(n,365)}))
    if m:=re.search(r"\bcandidate\s*#(\d+)\b",q,re.I):
        plan.append(("find_candidate",{"query":m[1]}))
    if not plan or re.search(r"\b(policy|document)\b",q,re.I) and not re.search(r"^who can join",q,re.I):
        plan.append(("search_documents",{"query":q}))
    return plan

def llm_plan(question):
    key=os.getenv("HIRE_LLM_API_KEY")
    if not key: return None
    base=os.getenv("HIRE_LLM_BASE","https://api.openai.com/v1").rstrip("/")
    payload={"model":os.getenv("HIRE_LLM_MODEL","gpt-4.1-mini"),"messages":[
        {"role":"system","content":"Choose at most two read-only tools that answer a recruiting question. Use the candidate availability tool for join-soon queries (default 14 days) and policy search for document questions. Return no tools for unrelated questions. For document search use words from the question. Do not ask for writes. Your output text is not shown."},
        {"role":"user","content":question}],"tools":TOOLS[:3],"tool_choice":"auto"}
    req=Request(base+"/chat/completions",json.dumps(payload).encode(),{"Authorization":f"Bearer {key}","Content-Type":"application/json"})
    try:
        with urlopen(req,timeout=8) as response:
            content=json.loads(response.read(256_000))
        calls=content["choices"][0]["message"].get("tool_calls") or []
        result=[]
        for call in calls[:2]:
            f=call["function"]; args=json.loads(f["arguments"])
            if f["name"] in {i[0] for i in SCHEMAS[:3]} and isinstance(args,dict):
                result.append((f["name"],args))
        return result or None
    except (OSError,ValueError,KeyError,TypeError,IndexError):
        return None

def execute(question,user,can_write):
    # Stage mutations need explicit, parseable intent. An LLM cannot create a write proposal from a read prompt.
    explicit=CHANGE.fullmatch(question)
    requested=default_plan(question)
    deterministic=explicit or any(n in {"candidate_availability","find_candidate"} for n,a in requested)
    model_plan=None if deterministic else llm_plan(question)
    # Preserve exact numeric days and entity intent from deterministic parsing.
    plan=requested if deterministic else (model_plan or requested)
    answers=[]; sources=[]; proposal=None
    def add_candidate(c):
        marker=f"Candidate #{c.id}"
        sources.append({"type":"record","label":marker,"detail":c.job.title})
        return f"{c.name} ({c.job.title}) · {c.stage} · available {c.available.isoformat()} [{marker}]"
    for name,args in plan[:3]:
        if name=="candidate_availability":
            days=args.get("days",14)
            if type(days) is not int: continue
            days=max(0,min(365,days))
            found=ready_candidates(days)
            if found:
                answers.append(f"Candidates available within {days} days (up to 8):\n"+"\n".join(add_candidate(c) for c in found))
            else:
                answers.append(f"No active candidates are recorded as available within {days} days. [Candidate register]")
                sources.append({"type":"record","label":"Candidate register","detail":"Live availability filter"})
        elif name=="find_candidate":
            target=args.get("query")
            c=candidate_lookup(target[:254]) if isinstance(target,str) else None
            if c: answers.append(add_candidate(c))
        elif name=="search_documents":
            # Search the actual question, not an invented query that can retrieve irrelevant text.
            for _,did,i,title,excerpt in search_documents(question):
                marker=f"{title} · excerpt {i}"
                sources.append({"type":"document","label":marker,"detail":f"Document #{did}"})
                answers.append(f"“{excerpt}” [{marker}]")
        elif name=="propose_stage_change" and explicit:
            c=candidate_lookup(explicit[1]); target=explicit[2].title()
            if c is None: answers.append("Use a unique candidate name or candidate #ID to propose a change.")
            elif not can_write: answers.append("Your account cannot change candidate records.")
            elif c.stage==target: answers.append(f"No change needed; already in {target}. "+add_candidate(c))
            else:
                change=Proposal.objects.create(actor=user,candidate=c,old_stage=c.stage,new_stage=target,expected_version=c.version)
                proposal={"token":str(change.token),"candidate":c.name,"candidate_id":c.id,"from":c.stage,"to":target,"expires":(change.created+timedelta(minutes=10)).isoformat()}
                answers.append(f"Proposed: move {c.name} from {c.stage} to {target}. No change has been made.")
                sources.append({"type":"record","label":f"Candidate #{c.id}","detail":c.job.title})
    return {"answer":"\n\n".join(answers) or UNKNOWN,"sources":sources,"proposal":proposal,"mode":"LLM-assisted routing" if model_plan and plan is model_plan else "Local tools"}
