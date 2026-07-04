# Sentinel — Audit-Ready Case-Triage Agent

An autonomous AI agent that triages compliance cases for **two regulated domains** —
fintech (AML / fraud review) and healthcare (claims & prior-authorization review).
Give it a case in plain English and a domain, and the agent redacts sensitive data,
retrieves the governing policy (RAG), scores risk with a deterministic rules engine,
decides **APPROVE / DENY / ESCALATE**, cites the exact policy clauses it used, and
writes an immutable audit record with tokens, cost, and latency.

It is served as a FastAPI web service with a landing page and interactive API docs.

This is the **capstone** of the Agentic AI Systems Engineer course. It stacks every
skill from Modules 1–9: tool calling, a domain system prompt, the agent loop, memory /
multistep reasoning, RAG over a policy knowledge base, guardrails, a deployed API,
file logging, and optional tracing.

> This README is the reference. **Type your own capstone**, then compare. When you push
> your version to your own public GitHub repo, write the README in your own words —
> that README is what makes someone want to interview you.

## What It Does

Give it a case and a domain. The agent decides, on its own, to:

1. **Redact** any PII / PHI (SSN, card/account numbers, MRN, email, phone) *before*
   anything is logged or sent to the model.
2. **Retrieve the governing policy** with the `search_policy` tool (RAG over the
   `policies/` knowledge base), so the decision is grounded in written policy.
3. **Score the risk** with the `score_risk` tool — a deterministic rules engine that
   returns LOW / MEDIUM / HIGH. The model never invents the number.
4. **Submit a structured decision** with `submit_decision` — APPROVE / DENY / ESCALATE,
   a confidence, a rationale, the exact policy clause IDs it relied on, and a
   recommended next action.

A safety override then refuses to let the model auto-approve a HIGH-risk or
low-confidence case — those are always escalated to a human. Every case appends one
line to an immutable audit trail.

## Architecture

- **LLM:** GPT-4o (OpenAI)
- **Tools:** `search_policy` (RAG), `score_risk` (deterministic rules), `submit_decision` (structured output)
- **Pattern:** the agent loop — bounded to 8 steps so it never spins forever
- **Guardrails:** regex PII/PHI redaction + a defense-in-depth approve→escalate override
- **API:** FastAPI — `POST /triage`, `GET /audit`, `GET /health`, and a `/` landing page
- **Observability:** optional Phoenix tracing + file logging (`sentinel_log_YYYY-MM-DD.txt`)
- **Audit trail:** append-only `audit_YYYY-MM-DD.jsonl`

## How to Run

1. Clone the repo and enter this folder.

2. Create and activate a virtual environment:
   ```bash
   python -m venv venv
   source venv/bin/activate          # Windows: venv\Scripts\activate
   ```

3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```

4. **Set your keys with `.env.example`.** This folder ships a `.env.example` — a
   template showing every environment variable the agent reads, with placeholder
   values. You never edit it; you copy it:
   ```bash
   cp .env.example .env
   ```
   Open `.env` and replace the placeholders with your real values:
   ```bash
   OPENAI_API_KEY=sk-your-real-key-here
   # Optional — Phoenix tracing (Module 9). Leave off if you don't need traces.
   PHOENIX_TRACING=true
   ```
   Then load it into your shell before running:
   ```bash
   export $(grep -v '^#' .env | xargs)     # Mac/Linux
   ```
   > **Why `.env.example` and not just `.env`?** Your real `.env` holds live secrets, so
   > it is **git-ignored** and never committed. But the next person to clone the repo
   > still needs to know *which* variables to set. `.env.example` is the committed,
   > secret-free contract that documents them — copy it, fill it in, and you're running.
   > Keys stay out of the codebase; the required config stays discoverable.

5. Start the server:
   ```bash
   python sentinel_agent.py
   ```
   This launches Uvicorn on `http://localhost:8000` with auto-reload. Running the
   script directly (rather than `uvicorn sentinel_agent:app --reload`) is the reliable
   way to start it: the runner explicitly excludes `venv/` and `__pycache__/` from the
   reload watcher, so the server doesn't restart in an endless loop when the virtualenv
   does routine background work.

6. Open the landing page and the interactive docs:
   - Landing page: <http://localhost:8000/>
   - API docs (test it here): <http://localhost:8000/docs>

## The `policies/` Directory — Why It Exists

The `policies/` folder **is the agent's knowledge base**. It holds two Markdown files,
one per domain:

- **`fintech_aml_policy.md`** — the AML / fraud review rules (CTR reporting thresholds,
  structuring, timing, new-payee and cross-border risk, and disposition rules). Each
  clause has an ID like `AML-1.1`.
- **`healthcare_claims_policy.md`** — the claims & prior-authorization rules (prior-auth
  requirements, high-dollar claims, duplicates, coding mismatches, disposition rules).
  Each clause has an ID like `CLM-1.1`.

**Why we need them:** an LLM answering compliance questions from memory is a liability —
you cannot audit *why* it decided something. Instead, `knowledge.py` reads every `*.md`
file in `policies/` at startup, chunks and embeds it into an in-memory Chroma vector
store, and tags each chunk by domain. When the agent calls `search_policy`, it retrieves
the actual clauses relevant to the case and cites their IDs in the decision. That is
what makes a decision **defensible**: it is grounded in written, version-controlled
policy, not in the model's memory.

**How the two files map to domains:** the filename prefix before the first underscore is
the domain. `fintech_aml_policy.md` → `fintech`, `healthcare_claims_policy.md` →
`healthcare`. To add a domain, drop a new `<domain>_..._policy.md` file in here — no code
change needed. To change a rule, edit the Markdown; the index rebuilds on the next start.

## Example

**Request** — `POST /triage`

```json
{
  "domain": "fintech",
  "case": "A $9,800 wire transfer at 3:14am to a newly added overseas payee, from an account that normally makes small domestic purchases."
}
```

**Response** (shape)

```json
{
  "case_id": "a1b2c3d4",
  "domain": "fintech",
  "redacted_case": "A $9,800 wire transfer at 3:14am to a newly added overseas payee, ...",
  "steps": ["search_policy", "score_risk", "submit_decision"],
  "override": null,
  "decision": "ESCALATE",
  "risk_level": "HIGH",
  "confidence": 0.82,
  "rationale": "Large near-threshold amount, unusual late-night timing, and a new cross-border payee together indicate elevated AML risk.",
  "policy_citations": ["AML-2.1", "AML-3.1", "AML-3.2", "AML-4.2"],
  "recommended_action": "Place a temporary hold and route to a human compliance officer for enhanced due diligence.",
  "tokens": 1840,
  "estimated_cost_usd": 0.0092,
  "latency_ms": 4120,
  "timestamp": "2026-07-04T13:14:00"
}
```

Then inspect the audit trail with `GET /audit` — the append-only record a reviewer reads.

## Capstone Completion Checklist

- [ ] Fresh virtual environment created and activated — `(venv)` visible
- [ ] All libraries installed inside the virtual environment
- [ ] `.env` created from `.env.example` and filled in — **not committed**
- [ ] Agent runs end-to-end and completes its goal
- [ ] Three tools working (`search_policy`, `score_risk`, `submit_decision`)
- [ ] Domain system prompt written
- [ ] `policies/` knowledge base loads and clauses are cited in decisions
- [ ] PII/PHI redaction and the approve→escalate override both firing
- [ ] FastAPI server runs locally — `/triage`, `/audit`, `/health` tested in the docs
- [ ] Logging writes to a file; audit trail appends one line per case
- [ ] Dockerfile created
- [ ] README includes venv + `.env.example` setup instructions
- [ ] `venv/` and `.env` listed in `.gitignore`
- [ ] Pushed to public GitHub — **no API keys in the repo**
- [ ] 60-second pitch written and rehearsed
- [ ] Virtual environment deactivated when done

## Your 60-Second Career Pitch

> 1. "I am an AI agent engineer."
> 2. "I build autonomous AI systems that use tools, memory, and planning loops to complete complex goals."
> 3. "In my capstone, I built Sentinel — an audit-ready case-triage agent for fintech and healthcare. It redacts sensitive data, grounds every decision in retrieved policy, scores risk with a deterministic rules engine, and writes an immutable audit trail — deployed as a FastAPI service."
> 4. "You can see the code at github.com/your-name/sentinel-agent — it is fully documented."
> 5. "I would love to show you how it works."

Five sentences. Sixty seconds. It answers the only question a hiring manager cares
about: **can this person build real things?**

---

*Agentic AI Systems Engineer · Rev. Dr. Emmanuel Naweji · [www.emmanuelnaweji.com](https://www.emmanuelnaweji.com) · Transformed 2 Succeed (T2S)*
