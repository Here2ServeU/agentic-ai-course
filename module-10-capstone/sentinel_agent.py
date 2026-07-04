# Module 10 · sentinel_agent.py — Sentinel: an audit-ready case-triage agent
# for regulated industries (fintech + healthcare).
#
# One agent, two domains. Give it a case in plain English and a domain
# ("fintech" or "healthcare"). It redacts sensitive data, retrieves the
# governing policy (RAG), scores risk with a deterministic rules engine,
# decides APPROVE / DENY / ESCALATE, cites the exact policy clauses it used,
# and writes an immutable audit record with tokens, cost, and latency.
#
# This is the capstone. It stacks every skill from Modules 1-9:
#   tool calling (M4), the agent loop (M4), memory/multistep (M5),
#   RAG over a policy knowledge base (M6), structured output, guardrails,
#   a deployed FastAPI service (M8-style), and observability (M9).
#
# Install: pip install -r requirements.txt
# Run:     python sentinel_agent.py               ->  http://localhost:8000/docs
#   (or)   uvicorn sentinel_agent:app --reload --reload-exclude "$PWD/venv"
#          NOTE: the exclude MUST be the venv's ABSOLUTE path ($PWD/venv). A bare
#          "uvicorn ... --reload" watches the venv too and loops forever; a
#          relative "venv" or "venv/*" glob does NOT actually exclude it.
# Keys (set in the environment, NEVER in this file):
#   export OPENAI_API_KEY='sk-...'
#   export PHOENIX_TRACING=true                    # optional — Phase 3, see OBSERVABILITY.md

import os
import re
import json
import time
import uuid
import logging
import datetime

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from openai import OpenAI

# ── Phase 3 · Observability with Phoenix (optional) ────────────────────────
# Set PHOENIX_TRACING=true and every OpenAI call in this process — the agent's
# reasoning AND the RAG embeddings — is auto-captured as a trace span you can
# inspect in the Phoenix UI (waterfall, tokens, latency, tool calls). Off by
# default so the core agent carries no extra dependencies. We instrument BEFORE
# importing knowledge so its embedding calls are traced too. See OBSERVABILITY.md.
if os.environ.get("PHOENIX_TRACING", "").lower() in ("1", "true", "yes"):
    from phoenix.otel import register
    from openinference.instrumentation.openai import OpenAIInstrumentor

    _tracer = register(project_name="kairos-sentinel-capstone", auto_instrument=True)
    OpenAIInstrumentor().instrument(tracer_provider=_tracer)

from knowledge import search_policy   # RAG over the policy knowledge base (Module 6)

MODEL = "gpt-4o"

# Where logs and the audit trail are written. Locally this is the project
# folder. On a serverless host (e.g. Vercel) the project is read-only, so set
# SENTINEL_DATA_DIR=/tmp in the dashboard — the only writable place there.
DATA_DIR = os.environ.get("SENTINEL_DATA_DIR", ".")
AUDIT_LOG = os.path.join(DATA_DIR, f"audit_{datetime.date.today()}.jsonl")

# Cost per token for gpt-4o, blended in/out for a simple estimate (Module 9).
COST_PER_TOKEN = 0.000005

logging.basicConfig(
    filename=os.path.join(DATA_DIR, f"sentinel_log_{datetime.date.today()}.txt"),
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)

client = OpenAI()


# ── Guardrail 1: redact PII / PHI BEFORE anything is logged or sent ────────
# In fintech this is PCI/GLBA; in healthcare it is HIPAA. Regulated shops
# require that sensitive identifiers never land in a log file or a prompt in
# the clear. We scrub first, then work with the scrubbed text only.
_REDACTIONS = [
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN]"),                 # SSN
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[CARD]"),             # card / account number
    (re.compile(r"\bMRN[:#]?\s*\w+\b", re.I), "[MRN]"),            # medical record number
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[EMAIL]"),          # email
    (re.compile(r"\b\d{3}[.\-]\d{3}[.\-]\d{4}\b"), "[PHONE]"),     # phone
]


def redact(text: str) -> str:
    """Replace sensitive identifiers with typed placeholders. Deterministic —
    a regex guardrail is auditable in a way an LLM-based scrubber is not."""
    for pattern, tag in _REDACTIONS:
        text = pattern.sub(tag, text)
    return text


# ── Tool: deterministic risk scorer ───────────────────────────────────────
# The LLM reasons; the *decision-grade* numbers come from code you can unit
# test and a regulator can read. Never let the model invent the risk score.
def score_risk(domain: str, signals: dict) -> str:
    score, reasons = 0, []

    def flag(condition, points, reason):
        nonlocal score
        if condition:
            score += points
            reasons.append(reason)

    if domain == "fintech":
        amount = float(signals.get("amount", 0) or 0)
        hour = int(signals.get("hour", 12) or 12)
        flag(amount >= 10000, 3, "amount at/above the $10,000 CTR reporting threshold")
        flag(1000 <= amount < 10000, 1, "moderate amount (>= $1,000)")
        flag(hour < 6 or hour >= 23, 2, "unusual late-night / early-morning timing")
        flag(signals.get("is_new_payee"), 2, "transfer to a newly added payee")
        flag(signals.get("is_cross_border"), 2, "cross-border transfer")
    elif domain == "healthcare":
        amount = float(signals.get("amount", 0) or 0)
        flag(amount >= 5000, 2, "high-dollar claim (>= $5,000)")
        flag(signals.get("prior_auth_required") and not signals.get("prior_auth_on_file"),
             3, "prior authorization required but not on file")
        flag(signals.get("code_mismatch"), 2, "diagnosis/procedure code mismatch")
        flag(signals.get("out_of_network"), 1, "out-of-network provider")
        flag(signals.get("duplicate_claim"), 3, "possible duplicate claim")

    level = "HIGH" if score >= 4 else "MEDIUM" if score >= 2 else "LOW"
    return json.dumps({"risk_level": level, "score": score, "reasons": reasons})


# ── Tool schemas the model can call ────────────────────────────────────────
tools = [
    {
        "type": "function",
        "function": {
            "name": "search_policy",
            "description": (
                "Retrieve the governing policy clauses for this case from the "
                "internal knowledge base. ALWAYS call this before deciding so "
                "your decision is grounded in written policy, not memory."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "what policy question to look up"},
                    "domain": {"type": "string", "enum": ["fintech", "healthcare"]},
                },
                "required": ["query", "domain"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "score_risk",
            "description": (
                "Compute a deterministic risk score (LOW/MEDIUM/HIGH) from the "
                "case's structured signals. Extract the signals from the case text."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "domain": {"type": "string", "enum": ["fintech", "healthcare"]},
                    "signals": {
                        "type": "object",
                        "description": (
                            "Extracted facts. fintech: amount, hour (0-23), "
                            "is_new_payee, is_cross_border. healthcare: amount, "
                            "prior_auth_required, prior_auth_on_file, code_mismatch, "
                            "out_of_network, duplicate_claim."
                        ),
                    },
                },
                "required": ["domain", "signals"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_decision",
            "description": (
                "Submit your final, structured triage decision. Call this exactly "
                "once, only after you have searched policy AND scored risk."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "decision": {"type": "string", "enum": ["APPROVE", "DENY", "ESCALATE"]},
                    "risk_level": {"type": "string", "enum": ["LOW", "MEDIUM", "HIGH"]},
                    "confidence": {"type": "number", "description": "0.0-1.0"},
                    "rationale": {"type": "string"},
                    "policy_citations": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "the specific policy clause IDs you relied on",
                    },
                    "recommended_action": {"type": "string"},
                },
                "required": [
                    "decision", "risk_level", "confidence",
                    "rationale", "policy_citations", "recommended_action",
                ],
            },
        },
    },
]


SYSTEM_PROMPT = """You are Sentinel, a senior compliance analyst that triages
cases for regulated institutions. You work two domains:
  - fintech: suspicious transactions, AML / fraud review
  - healthcare: insurance claim and prior-authorization review

Your process for EVERY case:
1. Call search_policy to pull the governing policy for this domain.
2. Extract the structured signals from the case and call score_risk.
3. Call submit_decision with a decision (APPROVE / DENY / ESCALATE), the risk
   level, a confidence from 0 to 1, a plain-English rationale, the exact policy
   clause IDs you relied on, and a recommended next action.

Rules that keep you audit-ready:
- Ground every decision in a retrieved policy clause. Cite the clause IDs.
- Never invent a risk number — use the score_risk tool's output.
- When the evidence is thin, the amount is large, or policy is ambiguous,
  choose ESCALATE and say why. Escalating is a correct answer, not a failure.
- A human reviews everything you escalate. Optimize for a decision they can
  trust and defend, not for closing the case yourself."""


def run_triage(case: str, domain: str) -> dict:
    """The agent loop. Returns a structured, audit-ready decision record."""
    case_id = str(uuid.uuid4())[:8]
    clean_case = redact(case)                       # Guardrail 1: scrub first
    started = time.time()

    logging.info(f"[{case_id}] TRIAGE START ({domain}) - {clean_case}")
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Domain: {domain}\nCase: {clean_case}"},
    ]

    total_tokens = 0
    decision = None
    steps = []

    for _ in range(8):  # bounded loop — never let an agent spin forever
        response = client.chat.completions.create(model=MODEL, messages=messages, tools=tools)
        total_tokens += response.usage.total_tokens
        msg = response.choices[0].message

        if not msg.tool_calls:
            # Model answered in prose without submitting — nudge it once.
            messages.append(msg)
            messages.append({"role": "user", "content": "Call submit_decision to finish."})
            continue

        messages.append(msg)
        for tc in msg.tool_calls:
            name = tc.function.name
            args = json.loads(tc.function.arguments)
            logging.info(f"[{case_id}] TOOL {name} - {args}")
            steps.append(name)

            if name == "submit_decision":
                decision = args
                result = json.dumps({"status": "recorded"})
            elif name == "search_policy":
                result = search_policy(args["query"], args.get("domain", domain))
            elif name == "score_risk":
                result = score_risk(args["domain"], args.get("signals", {}))
            else:
                result = json.dumps({"error": f"unknown tool {name}"})

            messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

        if decision is not None:
            break

    if decision is None:
        decision = {
            "decision": "ESCALATE", "risk_level": "HIGH", "confidence": 0.0,
            "rationale": "Agent did not reach a decision within the step budget.",
            "policy_citations": [], "recommended_action": "Manual review required.",
        }

    # ── Guardrail 2: defense-in-depth override ────────────────────────────
    # We do NOT let the model self-approve a high-risk or low-confidence case.
    # A human always sees those. This is the difference between a demo and
    # something a compliance team would put in front of an auditor.
    override = None
    if decision["decision"] == "APPROVE" and (
        decision["risk_level"] == "HIGH" or float(decision.get("confidence", 0)) < 0.6
    ):
        override = f"APPROVE→ESCALATE ({decision['risk_level']} risk / conf {decision.get('confidence')})"
        decision["decision"] = "ESCALATE"
        decision["recommended_action"] = "Auto-escalated to a human reviewer. " + decision["recommended_action"]

    latency_ms = int((time.time() - started) * 1000)
    cost = round(total_tokens * COST_PER_TOKEN, 4)

    record = {
        "case_id": case_id,
        "domain": domain,
        "redacted_case": clean_case,
        "steps": steps,
        "override": override,
        **decision,
        "tokens": total_tokens,
        "estimated_cost_usd": cost,
        "latency_ms": latency_ms,
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
    }

    # ── Immutable audit trail ─────────────────────────────────────────────
    # One append-only JSON line per case. This is the artifact SOX / HIPAA
    # auditors ask for: who decided what, on which policy, at what cost.
    with open(AUDIT_LOG, "a") as f:
        f.write(json.dumps(record) + "\n")

    logging.info(f"[{case_id}] DECISION {record['decision']} ({record['risk_level']}) "
                 f"conf={record['confidence']} cost=${cost} {latency_ms}ms")
    return record


# ── FastAPI service ────────────────────────────────────────────────────────
app = FastAPI(
    title="Sentinel — Regulated Case-Triage Agent",
    description=(
        "Audit-ready triage for fintech and healthcare compliance teams.\n\n"
        "Built by **Rev. Dr. Emmanuel Naweji** — founder of "
        "[Transformed 2 Succeed](https://www.emmanuelnaweji.com) and researcher at "
        "[National University](https://www.nu.edu). "
        "Visit the [home page](/) for more."
    ),
    contact={"name": "Rev. Dr. Emmanuel Naweji", "url": "https://www.emmanuelnaweji.com"},
)


# ── Landing page ───────────────────────────────────────────────────────────
# A simple, self-contained home page served at the site root. Introduces the
# project and its author, and links to Transformed 2 Succeed and National
# University. Styled inline (no external assets) and theme-aware.
_LANDING_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel — Regulated Case-Triage Agent</title>
<style>
  :root { color-scheme: light dark; }
  * { box-sizing: border-box; }
  body {
    margin: 0; min-height: 100vh;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.6; color: #1a1a2e; background: #f4f6fb;
    display: flex; align-items: center; justify-content: center; padding: 2rem;
  }
  @media (prefers-color-scheme: dark) {
    body { color: #e8e8f0; background: #12131a; }
    .card { background: #1c1e2a !important; box-shadow: 0 10px 40px rgba(0,0,0,.5) !important; }
    .muted { color: #a0a3b8 !important; }
    a { color: #7aa2ff !important; }
    .pill { background: #2a2d3d !important; color: #c8cbe0 !important; }
  }
  .card {
    max-width: 640px; width: 100%; background: #fff; border-radius: 18px;
    box-shadow: 0 10px 40px rgba(30,40,90,.12); padding: 2.5rem 2.75rem;
  }
  .eyebrow { font-size: .8rem; letter-spacing: .12em; text-transform: uppercase; color: #6b7cff; font-weight: 700; margin: 0 0 .4rem; }
  h1 { font-size: 1.9rem; margin: 0 0 .25rem; line-height: 1.2; }
  h2 { font-size: 1.05rem; margin: 1.8rem 0 .5rem; }
  .muted { color: #5a5f7a; }
  p { margin: .6rem 0; }
  a { color: #3a5bd0; text-decoration: none; font-weight: 600; }
  a:hover { text-decoration: underline; }
  .pill { display: inline-block; background: #eef1fb; color: #3a4680; border-radius: 999px; padding: .3rem .8rem; font-size: .82rem; font-weight: 600; margin: .2rem .3rem .2rem 0; }
  .links { margin-top: 1.4rem; display: flex; flex-wrap: wrap; gap: .6rem; }
  .btn { display: inline-block; background: #3a5bd0; color: #fff !important; padding: .6rem 1.1rem; border-radius: 10px; font-weight: 600; }
  .btn.secondary { background: transparent; color: #3a5bd0 !important; border: 1.5px solid #3a5bd0; }
  hr { border: none; border-top: 1px solid rgba(120,120,160,.2); margin: 1.8rem 0; }
  footer { margin-top: 1.6rem; font-size: .85rem; }
</style>
</head>
<body>
  <main class="card">
    <p class="eyebrow">Regulated Case-Triage Agent</p>
    <h1>Sentinel</h1>
    <p class="muted">An audit-ready AI agent that triages fintech and healthcare
    compliance cases — redacting sensitive data, grounding every call in written
    policy, scoring risk with deterministic rules, and writing an immutable audit
    trail. A human always reviews the escalations.</p>

    <div>
      <span class="pill">PII / PHI redaction</span>
      <span class="pill">Policy-grounded (RAG)</span>
      <span class="pill">Deterministic risk scoring</span>
      <span class="pill">Safety override</span>
      <span class="pill">Immutable audit log</span>
    </div>

    <hr>

    <h2>About the author</h2>
    <p><strong>Rev. Dr. Emmanuel Naweji</strong> is the founder of
    <a href="https://www.emmanuelnaweji.com" target="_blank" rel="noopener">Transformed 2 Succeed</a>,
    an initiative dedicated to equipping people and organizations to grow through
    faith, leadership, and practical skill-building.</p>
    <p>He also conducts research at
    <a href="https://www.nu.edu" target="_blank" rel="noopener">National University</a>,
    where his work advances the responsible use of AI in regulated, high-stakes
    domains — the very problem this project demonstrates.</p>

    <div class="links">
      <a class="btn" href="/docs">Open the API &rarr;</a>
      <a class="btn secondary" href="https://www.emmanuelnaweji.com" target="_blank" rel="noopener">Transformed 2 Succeed</a>
      <a class="btn secondary" href="https://www.nu.edu" target="_blank" rel="noopener">National University</a>
    </div>

    <footer class="muted">&copy; Rev. Dr. Emmanuel Naweji · Transformed 2 Succeed</footer>
  </main>
</body>
</html>"""


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home():
    """Landing page — project overview and author bio."""
    return _LANDING_PAGE


class TriageRequest(BaseModel):
    domain: str = Field(..., description="fintech or healthcare")
    case: str = Field(..., description="the case to triage, in plain English")


@app.post("/triage")
def triage(request: TriageRequest):
    return run_triage(request.case, request.domain)


@app.get("/audit")
def audit(limit: int = 20):
    """Return the most recent audit records — the trail a reviewer inspects."""
    if not os.path.exists(AUDIT_LOG):
        return {"records": []}
    with open(AUDIT_LOG) as f:
        lines = [json.loads(line) for line in f if line.strip()]
    return {"records": lines[-limit:]}


@app.get("/health")
def health():
    return {"status": "ok", "model": MODEL}


# ── Local dev runner ───────────────────────────────────────────────────────
# Run with `python sentinel_agent.py`. Auto-reload watches ONLY this directory
# and explicitly excludes venv/ and __pycache__/, so editing a package (or the
# venv doing routine background work) no longer restarts the server.
if __name__ == "__main__":
    import uvicorn

    # The reload loop happens because the virtualenv lives INSIDE this project,
    # so uvicorn's watcher sees every change under venv/ (macOS Spotlight, pip,
    # background package activity) and restarts endlessly.
    #
    # uvicorn's reload filter only excludes a directory when the exclude entry is
    # that directory's ABSOLUTE path (it checks `exclude_dir in path.parents`, and
    # the watcher reports absolute paths). Two gotchas we work around here:
    #   - a "venv/*" glob or a relative "venv" never matches, so it doesn't exclude
    #   - a non-existent absolute path crashes Config on Python 3.14 (Path.glob no
    #     longer accepts absolute patterns) — so we only pass dirs that exist.
    here = os.path.dirname(os.path.abspath(__file__))
    exclude_dirs = [
        os.path.join(here, name)
        for name in ("venv", ".venv", "env", "__pycache__")
        if os.path.isdir(os.path.join(here, name))
    ]

    uvicorn.run(
        "sentinel_agent:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
        reload_excludes=exclude_dirs + ["*.txt", "*.log"],
    )