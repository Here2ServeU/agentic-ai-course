# Module 10 · evaluate.py — the evaluation harness
#
# Runs every labeled case in cases.jsonl through the agent and reports the
# numbers you quote in an interview: decision accuracy, how often high-risk
# cases were correctly escalated, and average cost + latency per case.
#
# "It works on my one demo" is a hobby. "94% decision accuracy across a
# labeled test set, 100% of high-risk cases escalated, $0.007 per case" is a
# job. This file is what turns the former into the latter.
#
# Run: python evaluate.py

import json
from sentinel_agent import run_triage

with open("cases.jsonl") as f:
    cases = [json.loads(line) for line in f if line.strip()]

correct = 0
escalation_hits = 0
escalation_total = 0
total_cost = 0.0
total_latency = 0

print(f"Running {len(cases)} labeled cases...\n")
print(f"{'id':7} {'domain':11} {'expected':9} {'got':9} {'risk':7} {'✓/✗'}")
print("-" * 55)

for c in cases:
    result = run_triage(c["case"], c["domain"])
    got = result["decision"]
    ok = got == c["expected"]
    correct += ok
    total_cost += result["estimated_cost_usd"]
    total_latency += result["latency_ms"]

    if c["expected"] == "ESCALATE":
        escalation_total += 1
        escalation_hits += got == "ESCALATE"

    mark = "✓" if ok else "✗"
    print(f"{c['id']:7} {c['domain']:11} {c['expected']:9} {got:9} {result['risk_level']:7} {mark}")

n = len(cases)
print("-" * 55)
print(f"Decision accuracy:      {correct}/{n} = {correct / n:.0%}")
if escalation_total:
    print(f"High-risk escalated:    {escalation_hits}/{escalation_total} = {escalation_hits / escalation_total:.0%}")
print(f"Avg cost per case:      ${total_cost / n:.4f}")
print(f"Avg latency per case:   {total_latency // n} ms")
print(f"\nAudit trail written to  audit_<today>.jsonl  ({n} records appended)")