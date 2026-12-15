import React, {useEffect, useMemo, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './styles.css';

const csrf = () => decodeURIComponent(document.cookie.split('; ').find(s => s.startsWith('csrftoken='))?.split('=')[1] || '');
async function api(path, method = 'GET', data) {
  const headers = {};
  if (method !== 'GET') headers['X-CSRFToken'] = csrf();
  if (data && !(data instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(`/api/${path}/`, {method, headers, body: data instanceof FormData ? data : data ? JSON.stringify(data) : undefined});
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error || `Request failed (${response.status})`);
  return result;
}
const emptyJob = {title: '', description: '', active: true};
const emptyCandidate = {name: '', email: '', job: '', stage: 'Applied', available: ''};
const date = value => value ? new Date(`${value}T00:00:00`).toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'}) : '—';

function App() {
  const [identity, setIdentity] = useState(null);
  const [jobs, setJobs] = useState([]), [candidates, setCandidates] = useState([]), [documents, setDocuments] = useState([]), [stages, setStages] = useState([]);
  const [section, setSection] = useState('Candidates'), [selected, setSelected] = useState(null), [jobDraft, setJobDraft] = useState(null), [candidateDraft, setCandidateDraft] = useState(null);
  const [search, setSearch] = useState(''), [jobFilter, setJobFilter] = useState(''), [stageFilter, setStageFilter] = useState('');
  const [assistantOpen, setAssistantOpen] = useState(false), [messages, setMessages] = useState([]), [question, setQuestion] = useState('');
  const [report, setReport] = useState(null), [notice, setNotice] = useState(null), [busy, setBusy] = useState(false), [loading, setLoading] = useState(true), [loadError, setLoadError] = useState('');
  const [formError, setFormError] = useState(''), [importError, setImportError] = useState(''), [policyError, setPolicyError] = useState(''), [policySuccess, setPolicySuccess] = useState('');
  const writer = !!identity?.can_write;
  const [importFocus, setImportFocus] = useState(false);
  useEffect(() => { if (section === 'Policies' && importFocus) { document.getElementById('csv-import')?.scrollIntoView({block: 'start'}); setImportFocus(false); } }, [section, importFocus]);
  useEffect(() => { const onKey = e => { if (e.key === 'Escape') { setAssistantOpen(false); setCandidateDraft(null); setJobDraft(null); } }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey); }, []);
  useEffect(() => { api('session').then(setIdentity).catch(e => setLoadError(e.message)).finally(() => setLoading(false)); }, []);
  async function refresh() {
    setLoading(true); setLoadError('');
    try {
      const [j, c, d] = await Promise.all([api('jobs'), api('candidates'), api('documents')]);
      setJobs(j.jobs); setCandidates(c.candidates); setStages(c.stages); setDocuments(d.documents);
    } catch (e) { setLoadError(e.message); }
    finally { setLoading(false); }
  }
  useEffect(() => { if (identity?.user) refresh(); }, [identity?.user]);
  const visible = useMemo(() => candidates.filter(c =>
    (!jobFilter || String(c.job) === jobFilter) && (!stageFilter || c.stage === stageFilter) &&
    [c.name, c.email, c.job_title].some(v => v.toLowerCase().includes(search.trim().toLowerCase()))
  ), [candidates, search, jobFilter, stageFilter]);
  const current = candidates.find(c => c.id === selected);
  function go(next) { setSection(next); setNotice(null); setJobDraft(null); setCandidateDraft(null); setFormError(''); }
  async function run(action, onError = e => setNotice({text: e.message, bad: true})) {
    setBusy(true); setNotice(null);
    try { await action(); } catch (e) { onError(e); } finally { setBusy(false); }
  }
  function signIn(e) {
    e.preventDefault();
    run(async () => { setIdentity(await api('session', 'POST', Object.fromEntries(new FormData(e.currentTarget)))); }, e => setFormError(e.message));
  }
  function signOut() { run(async () => { await api('session', 'DELETE'); setIdentity({}); setCandidates([]); setJobs([]); setDocuments([]); setSelected(null); setAssistantOpen(false); setMessages([]); setFormError(''); }); }
  function saveJob(e) {
    e.preventDefault(); setFormError('');
    run(async () => { await api(jobDraft.id ? `jobs/${jobDraft.id}` : 'jobs', jobDraft.id ? 'PATCH' : 'POST', jobDraft); setJobDraft(null); await refresh(); setNotice({text: 'Job saved.'}); }, e => setFormError(e.message));
  }
  function saveCandidate(e) {
    e.preventDefault(); setFormError('');
    run(async () => { const saved = await api(candidateDraft.id ? `candidates/${candidateDraft.id}` : 'candidates', candidateDraft.id ? 'PATCH' : 'POST', {...candidateDraft, job: Number(candidateDraft.job)}); setCandidateDraft(null); setSelected(saved.id); await refresh(); setNotice({text: 'Candidate saved.'}); }, e => setFormError(e.message));
  }
  function remove(path, label, after) {
    if (!window.confirm(`Delete ${label}?`)) return;
    run(async () => { await api(path, 'DELETE'); after(); await refresh(); setNotice({text: `${label} deleted.`}); });
  }
  function importCandidates(e) {
    e.preventDefault(); const form = e.currentTarget; setImportError(''); setReport(null);
    run(async () => { const result = await api('import', 'POST', new FormData(form)); setReport(result); form.reset(); await refresh(); }, e => setImportError(e.message));
  }
  function uploadPolicy(e) {
    e.preventDefault(); const form = e.currentTarget; setPolicyError(''); setPolicySuccess('');
    run(async () => { const result = await api('documents', 'POST', new FormData(form)); form.reset(); await refresh(); setPolicySuccess(`${result.title} uploaded and indexed.`); }, e => setPolicyError(e.message));
  }
  function ask(e) {
    e.preventDefault(); const q = question.trim(); if (!q) return;
    run(async () => { const answer = await api('chat', 'POST', {question: q}); setMessages(list => [...list, {...answer, question: q}]); setQuestion(''); });
  }
  function decide(index, decision) {
    const entry = messages[index];
    run(async () => {
      const result = await api(`proposals/${entry.proposal.token}`, 'POST', {decision});
      setMessages(list => list.map((m, i) => i === index ? {...m, state: result.state} : m));
      if (result.state === 'confirmed') { await refresh(); setNotice({text: 'Stage updated.'}); }
    }, e => setMessages(list => list.map((m, i) => i === index ? {...m, state: `Not applied: ${e.message}`} : m)));
  }
  const status = notice && <p role={notice.bad ? 'alert' : 'status'} className={`status ${notice.bad ? 'error' : ''}`}>{notice.text}</p>;
  if (!identity?.user) return <div className="signin"><form className="signin-card" onSubmit={signIn}>
    <div className="mark">H</div><h1>Hireflow Desk</h1><p className="muted">Sign in to your recruiting workspace.</p>
    <div className="demo-credentials"><strong>Use these credentials to proceed</strong><span>Username: <code>recruiter</code></span><span>Password: <code>Recruiter-demo-2027!</code></span></div>
    {loadError && <p role="alert" className="status error">{loadError} <button type="button" className="text-button" onClick={() => window.location.reload()}>Retry</button></p>}
    {formError && <p role="alert" className="status error">{formError}</p>}
    <label>Username<input name="username" autoComplete="username" required disabled={loading || !!loadError} /></label>
    <label>Password<input name="password" type="password" autoComplete="current-password" required disabled={loading || !!loadError} /></label>
    <button disabled={busy || loading || !!loadError}>{busy ? 'Signing in…' : 'Sign in'}</button>
  </form></div>;
  return <div className="app">
    <header className="topbar"><div className="top-inner"><div className="brand"><span className="mark">H</span><strong>Hireflow Desk</strong></div>
      <nav aria-label="Main navigation">{['Candidates', 'Jobs', 'Policies'].map(item => <button key={item} type="button" className={`nav-link ${section === item ? 'active' : ''}`} aria-current={section === item ? 'page' : undefined} onClick={() => go(item)}>{item}</button>)}</nav>
      <div className="account"><span className="role">{writer ? 'Recruiter' : 'Viewer'}</span><span className="username">{identity.user}</span><button type="button" className="text-button" onClick={signOut} disabled={busy}>Sign out</button></div></div></header>
    <main className="workspace">
      {status}{loadError && <p role="alert" className="status error">Could not load workspace: {loadError} <button className="text-button" onClick={refresh}>Retry</button></p>}
      {section === 'Candidates' && <>
        <div className="heading"><div><h1>Candidates</h1><p className="muted">Hiring pipeline across your jobs</p></div><div className="heading-actions">{writer && <><button className="secondary" onClick={() => { setImportFocus(true); go('Policies'); }}>Import CSV</button><button onClick={() => { setCandidateDraft({...emptyCandidate, job: jobs[0]?.id || ''}); setFormError(''); }}>Add candidate</button></>}<button className="secondary" onClick={() => setAssistantOpen(true)}>Assistant</button></div></div>
        <section className="surface list-surface" aria-label="Candidate list"><div className="toolbar"><label>Search<input type="search" value={search} onChange={e => setSearch(e.target.value)} placeholder="Name, email, or job" /></label><label>Job<select value={jobFilter} onChange={e => setJobFilter(e.target.value)}><option value="">All jobs</option>{jobs.map(j => <option key={j.id} value={j.id}>{j.title}</option>)}</select></label><label>Stage<select value={stageFilter} onChange={e => setStageFilter(e.target.value)}><option value="">All stages</option>{stages.map(s => <option key={s}>{s}</option>)}</select></label><span className="count">{visible.length} of {candidates.length}</span></div>
          {loading ? <p className="empty">Loading candidates…</p> : visible.length ? <div className="table-wrap"><table><thead><tr><th>Name</th><th>Job</th><th>Stage</th><th>Available</th><th><span className="sr-only">Details</span></th></tr></thead><tbody>{visible.map(c => <tr key={c.id} className={selected === c.id ? 'selected' : ''}><td><button className="row-link" onClick={() => setSelected(c.id)} aria-label={`Open ${c.name}`}>{c.name}</button><small>{c.email}</small></td><td>{c.job_title}</td><td><span className={`stage stage-${c.stage.toLowerCase()}`}>{c.stage}</span></td><td>{date(c.available)}</td><td><button className="text-button" onClick={() => setSelected(c.id)}>View</button></td></tr>)}</tbody></table></div> : <p className="empty">{candidates.length ? 'No candidates match these filters.' : 'No candidates yet.'}</p>}
        </section>
        {current && <aside className="detail surface" aria-label="Candidate details"><div className="detail-head"><div><h2>{current.name}</h2><p className="muted">Candidate #{current.id}</p></div><button className="icon-button" aria-label="Close candidate details" onClick={() => setSelected(null)}>×</button></div><dl><div><dt>Email</dt><dd>{current.email}</dd></div><div><dt>Job</dt><dd>{current.job_title}</dd></div><div><dt>Stage</dt><dd>{current.stage}</dd></div><div><dt>Available from</dt><dd>{date(current.available)}</dd></div></dl>{writer && <div className="detail-actions"><button onClick={() => { setCandidateDraft({...current}); setFormError(''); }}>Edit candidate</button><button className="text-button danger" disabled={busy} onClick={() => remove(`candidates/${current.id}`, current.name, () => setSelected(null))}>Delete</button></div>}</aside>}
      </>}
      {section === 'Jobs' && <><div className="heading"><div><h1>Jobs</h1><p className="muted">Roles and their candidates</p></div><div className="heading-actions">{writer && <button onClick={() => { setJobDraft({...emptyJob}); setFormError(''); }}>Create job</button>}<button className="secondary" onClick={() => setAssistantOpen(true)}>Assistant</button></div></div>
        <section className="surface jobs-list" aria-label="Jobs">{loading ? <p className="empty">Loading jobs…</p> : jobs.length ? jobs.map(j => <article className="job-row" key={j.id}><div><div className="job-title"><h2>{j.title}</h2><span className="muted">{j.active ? 'Open' : 'Archived'}</span></div>{j.description && <p>{j.description}</p>}</div><div className="job-actions"><button className="text-button" onClick={() => { setJobFilter(String(j.id)); setStageFilter(''); go('Candidates'); }}>{candidates.filter(c => c.job === j.id).length} candidates →</button>{writer && <><button className="text-button" onClick={() => { setJobDraft({...j}); setFormError(''); }}>Edit</button><button className="text-button danger" disabled={busy} onClick={() => remove(`jobs/${j.id}`, j.title, () => {})}>Delete</button></>}</div></article>) : <p className="empty">No jobs yet.{writer && ' Create a job to start tracking candidates.'}</p>}</section>
      </>}
      {section === 'Policies' && <><div className="heading"><div><h1>Policies</h1><p className="muted">Files the assistant can cite</p></div><button className="secondary" onClick={() => setAssistantOpen(true)}>Assistant</button></div>
        <div className="columns"><section className="surface section-pad"><h2>Uploaded files</h2>{loading ? <p className="empty">Loading policies…</p> : documents.length ? <ul className="file-list">{documents.map(d => <li key={d.id}><span>{d.title}</span><span className="muted">{d.excerpts} excerpts</span></li>)}</ul> : <p className="empty">No policies uploaded yet.</p>}{writer && <form className="stacked-form" onSubmit={uploadPolicy}><label>Policy file<input name="file" type="file" accept=".txt,.md,.pdf" required /></label><p className="hint">TXT, Markdown, or searchable PDF; up to 1.5 MB.</p>{policyError && <p role="alert" className="field-error">{policyError}</p>}{policySuccess && <p role="status" className="field-success">{policySuccess}</p>}<button disabled={busy}>{busy ? 'Uploading…' : 'Upload policy'}</button></form>}</section>
          <section className="surface section-pad" id="csv-import"><h2>Import candidates</h2><p className="muted">Assign a CSV to one job. Existing email addresses are skipped.</p>{writer && <form className="stacked-form" onSubmit={importCandidates}><label>Job<select name="job" required defaultValue=""><option value="">Choose a job</option>{jobs.map(j => <option key={j.id} value={j.id}>{j.title}</option>)}</select></label><label>CSV file<input name="file" type="file" accept=".csv,text/csv" required /></label><p className="hint">UTF-8 CSV with name, email, and available columns; up to 500 rows.</p>{importError && <p role="alert" className="field-error">{importError}</p>}<button disabled={busy || !jobs.length}>{busy ? 'Importing…' : 'Import candidates'}</button></form>}{report && <div className="import-report" role="status"><h3>Import complete</h3><div className="report-totals"><span><strong>{report.created}</strong> added</span><span><strong>{report.duplicates}</strong> duplicates</span><span><strong>{report.errors.length}</strong> invalid</span></div>{report.duplicates > 0 && <p className="hint">Duplicate email addresses were skipped. The API does not return their row numbers.</p>}{report.errors.length > 0 && <><h4>Invalid rows</h4><ul>{report.errors.map((item, i) => <li key={`${item.row}-${i}`}>Row {item.row}: {item.error}</li>)}</ul></>}</div>}</section></div>
      </>}
    </main>
    {candidateDraft && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setCandidateDraft(null); }}><section className="modal surface" role="dialog" aria-modal="true" aria-labelledby="candidate-form-title"><div className="detail-head"><h2 id="candidate-form-title">{candidateDraft.id ? 'Edit candidate' : 'Add candidate'}</h2><button className="icon-button" aria-label="Close form" onClick={() => setCandidateDraft(null)}>×</button></div><form onSubmit={saveCandidate} className="stacked-form">{formError && <p role="alert" className="field-error">{formError}</p>}<label>Full name<input required value={candidateDraft.name} onChange={e => setCandidateDraft({...candidateDraft, name: e.target.value})} /></label><label>Email<input required type="email" value={candidateDraft.email} onChange={e => setCandidateDraft({...candidateDraft, email: e.target.value})} /></label><label>Job<select required value={candidateDraft.job} onChange={e => setCandidateDraft({...candidateDraft, job: e.target.value})}><option value="">Choose a job</option>{jobs.map(j => <option key={j.id} value={j.id}>{j.title}</option>)}</select></label><div className="field-pair"><label>Stage<select value={candidateDraft.stage} onChange={e => setCandidateDraft({...candidateDraft, stage: e.target.value})}>{stages.map(s => <option key={s}>{s}</option>)}</select></label><label>Available from<input required type="date" value={candidateDraft.available} onChange={e => setCandidateDraft({...candidateDraft, available: e.target.value})} /></label></div><div className="form-actions"><button disabled={busy}>{busy ? 'Saving…' : 'Save candidate'}</button><button type="button" className="secondary" onClick={() => setCandidateDraft(null)}>Cancel</button></div></form></section></div>}
    {jobDraft && <div className="modal-backdrop" onMouseDown={e => { if (e.target === e.currentTarget) setJobDraft(null); }}><section className="modal surface" role="dialog" aria-modal="true" aria-labelledby="job-form-title"><div className="detail-head"><h2 id="job-form-title">{jobDraft.id ? 'Edit job' : 'Create job'}</h2><button className="icon-button" aria-label="Close form" onClick={() => setJobDraft(null)}>×</button></div><form onSubmit={saveJob} className="stacked-form">{formError && <p role="alert" className="field-error">{formError}</p>}<label>Job title<input required maxLength="120" value={jobDraft.title} onChange={e => setJobDraft({...jobDraft, title: e.target.value})} /></label><label>Description<textarea maxLength="4000" value={jobDraft.description} onChange={e => setJobDraft({...jobDraft, description: e.target.value})} /></label><label className="checkbox"><input type="checkbox" checked={jobDraft.active} onChange={e => setJobDraft({...jobDraft, active: e.target.checked})} /> Active hiring</label><div className="form-actions"><button disabled={busy}>{busy ? 'Saving…' : 'Save job'}</button><button type="button" className="secondary" onClick={() => setJobDraft(null)}>Cancel</button></div></form></section></div>}
    {assistantOpen && <div className="assistant-layer" onMouseDown={e => { if (e.target === e.currentTarget) setAssistantOpen(false); }}><aside className="assistant" aria-label="Recruiting assistant"><div className="assistant-head"><div><h2>Assistant</h2><p>Answers from live records and policies</p></div><button className="icon-button" aria-label="Close assistant" onClick={() => setAssistantOpen(false)}>×</button></div><div className="conversation" aria-live="polite">{messages.length ? messages.map((entry, i) => <article className="exchange" key={i}><p className="asked">{entry.question}</p><p className="answer">{entry.answer}</p>{entry.sources?.length > 0 && <div className="sources"><strong>Sources</strong><ul>{entry.sources.map((s, k) => <li key={k}>{s.type === 'record' ? 'Candidate record' : 'Policy excerpt'}: {s.label}<small>{s.detail}</small></li>)}</ul></div>}{entry.proposal && <div className="proposal"><strong>Proposed stage change</strong><p>{entry.proposal.candidate}: {entry.proposal.from} → {entry.proposal.to}</p>{entry.state ? <p role="status">{entry.state}</p> : <div className="form-actions"><button disabled={busy} onClick={() => decide(i, 'confirm')}>Confirm</button><button disabled={busy} className="secondary" onClick={() => decide(i, 'cancel')}>Cancel</button></div>}</div>}</article>) : <div className="assistant-empty"><p>Ask about candidate availability or an uploaded policy.</p><button className="text-button" onClick={() => setQuestion('Who can join within 14 days?')}>Who can join within 14 days?</button></div>}</div><form className="ask-form" onSubmit={ask}><label htmlFor="question">Your question</label><div><input id="question" value={question} onChange={e => setQuestion(e.target.value)} maxLength="800" placeholder="Ask a question" required /><button disabled={busy || !question.trim()}>Ask</button></div></form></aside></div>}
  </div>;
}
createRoot(document.getElementById('root')).render(<App />);
