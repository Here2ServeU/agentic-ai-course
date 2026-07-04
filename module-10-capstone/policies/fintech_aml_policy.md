# Fintech AML & Fraud Review Policy

This policy governs the review and disposition of customer transactions for
anti-money-laundering (AML) and fraud purposes. Each clause carries an ID that
must be cited on any triage decision that relies on it.

## AML-1 — Currency Transaction Reporting (CTR)

**AML-1.1** Any single transaction at or above USD $10,000 crosses the CTR
reporting threshold and must be reported to FinCEN. Such a transaction may not
be auto-approved; it must be ESCALATED to a human compliance officer.

**AML-1.2** Structuring — a pattern of transactions kept just under $10,000 to
evade CTR reporting — is itself a reportable event. Multiple transfers between
$1,000 and $9,999 in a short window must be ESCALATED for review.

## AML-2 — Transaction Timing and Behavior

**AML-2.1** Transactions initiated during unusual hours (before 06:00 or at or
after 23:00 local time) that deviate from the customer's established pattern are
a fraud signal and raise the risk level.

**AML-2.2** A transaction that is consistent with the customer's established
history — same payee, comparable amount, normal hours, domestic — is LOW risk
and may be APPROVED absent any other flag.

## AML-3 — Payee and Destination Risk

**AML-3.1** Transfers to a newly added payee within 30 days of that payee being
added carry elevated fraud risk and must be weighed heavily in the risk score.

**AML-3.2** Cross-border transfers, especially to jurisdictions the customer has
no prior relationship with, are a heightened AML risk and require enhanced due
diligence. A large cross-border transfer to a new foreign payee must be
ESCALATED.

## AML-4 — Disposition Rules

**AML-4.1** APPROVE only when risk is LOW and the transaction is consistent with
the customer's established behavior.

**AML-4.2** ESCALATE whenever risk is HIGH, when the CTR threshold is met, or
when the model's confidence is below 0.6. A human always reviews these.

**AML-4.3** DENY only where policy explicitly prohibits the transaction (e.g. a
sanctioned destination). When in doubt, ESCALATE rather than DENY.
