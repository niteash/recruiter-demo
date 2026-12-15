# Explain the implementation in five minutes

1. Draw Browser → Vite proxy → Django endpoints → SQLite. Show where the candidate row and version are stored.
2. Import the sample CSV into a job. Explain why normalization happens before writes, how email deduplication works, and why the report shows rejected rows.
3. Upload a fictional policy and show a cited answer. Explain why Django, not the model, renders the evidence. Then ask an unrelated question to show the fallback.
4. Propose a candidate stage change. Before clicking Confirm, check the candidate table and explain why it is unchanged. Cancel once; then propose again and confirm.
5. Explain one failure case without hand-waving: edit a candidate directly after the proposal, then try to confirm. The optimistic version check rejects the stale proposal. Show the viewer test as evidence that hiding a button is not authorization.
6. Give one real limitation: matching document terms is cheap and traceable, but can miss paraphrases. If extending it, measure retrieval quality with a small labeled question set before switching to embeddings.
