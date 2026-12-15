# Hireflow Desk

Hireflow Desk is a recruiting workspace built for the Defitex Agentic AI Full Stack Developer Intern take-home. It replaces a candidate spreadsheet with a searchable hiring pipeline, a CSV importer, and an assistant that cites its sources. The assistant can propose a stage change, but only an authorized recruiter can approve it.

**Stack:** React + Vite, Django JSON API, and SQLite.

## Run locally

**Requirements:** Python 3.10+, Node.js 22+, and npm. No API key is required for the demo.

From the repository root, start Django in one terminal:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000
```

From the repository root, start React in a second terminal:

```bash
cd web
npm ci
npm run dev
```

Open [http://127.0.0.1:5173/](http://127.0.0.1:5173/). Keep both terminals running. Vite proxies API requests to Django on port 8000.

| Local demo username | Password | Access |
| --- | --- | --- |
| `recruiter` | `Recruiter-demo-2027!` | Manage jobs and candidates, import CSVs, upload policies, and approve stage changes |
| `viewer` | `Viewer-demo-2027!` | Browse records and ask read-only questions |

These accounts and sample records are for local development only. Do not expose the demo servers or upload real applicant data.

## Reviewer walkthrough

1. **Manage the pipeline.** Sign in as Recruiter. Find a candidate using search and the job or stage filters. Open their details without losing the filters. Use **Jobs** to create or edit a role and jump to its candidates.
2. **Import a messy spreadsheet.** In **Policies**, import [`samples/messy-candidates.csv`](samples/messy-candidates.csv) into **Frontend Engineer**. On a fresh seed, expect **2 added, 2 duplicates, and 3 invalid rows**. The importer trims whitespace, normalizes emails and stages, and reports invalid row numbers.
3. **Check citations.** Open **Assistant** and ask “Who can join within 14 days?” to see live candidate sources. Upload a fictional policy under **Policies** and ask about a detail in it. The seeded policy also supports “What is the interview reimbursement policy?” Ask something unrelated to see what the assistant does when it has no source.
4. **Try an approval.** Ask `Move candidate #<ID> to Interview` for a candidate in a different stage. Cancel the first proposal and check that the stage is unchanged. Ask again and confirm to apply the change. Sign in as Viewer to verify that the same write request is denied.

## Design decisions

- **Answers are grounded in records.** The server returns live candidate information or matching policy excerpts with citations. Policy search is keyword-based and supports TXT, Markdown, and text-based PDFs; it does not run OCR. If there is no supporting evidence, the assistant says it does not know.
- **Django enforces write permissions.** Authentication uses Django sessions and CSRF checks. Stage proposals are tied to the recruiter, expire after ten minutes, and can be confirmed only once. The server checks permissions again and rejects stale proposals if the candidate changed in the meantime.
- **The local demo is self-contained.** An optional OpenAI-compatible provider can help route read questions. Configure `HIRE_LLM_API_KEY`, `HIRE_LLM_BASE`, and `HIRE_LLM_MODEL` in the Django terminal if you want to try it. The provider receives the question and descriptions of read tools, not candidate rows or policy excerpts. It has no write tools. The provider path is mock-tested; live-provider behavior has not been verified.

## Checks

From the repository root, after installing dependencies:

```bash
source .venv/bin/activate
python manage.py test
(cd web && npm run build)
```

The 14 backend tests cover the core CRUD, CSV validation, citation and unknown-answer behavior, mocked tool calling, and the write approval rules. This take-home uses one shared demo workspace; it is not a production multi-tenant system.
