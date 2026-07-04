# Healthcare Claims & Prior-Authorization Review Policy

This policy governs the review of insurance claims and prior-authorization
requests. Each clause carries an ID that must be cited on any triage decision
that relies on it.

## CLM-1 — Prior Authorization

**CLM-1.1** Services designated as requiring prior authorization may not be paid
unless a valid authorization is on file at the time of service. A claim for such
a service with no authorization on file must be ESCALATED, not auto-approved.

**CLM-1.2** An expired or mismatched authorization (wrong procedure, wrong date
of service) is treated the same as a missing authorization under CLM-1.1.

## CLM-2 — High-Dollar Claims

**CLM-2.1** Claims at or above USD $5,000 are high-dollar and receive enhanced
review. They may not be auto-approved when combined with any other risk flag.

## CLM-3 — Duplicate and Fraud Signals

**CLM-3.1** A claim that matches a previously submitted claim on member,
provider, procedure, and date is a suspected duplicate and must be ESCALATED for
investigation before payment.

**CLM-3.2** A diagnosis/procedure code mismatch — where the billed procedure is
not consistent with the stated diagnosis — is a coding-integrity flag that
raises the risk level.

**CLM-3.3** Out-of-network provider claims receive additional scrutiny but are
not, by themselves, grounds to deny.

## CLM-4 — Disposition Rules

**CLM-4.1** APPROVE only when risk is LOW: authorization requirements are met,
the amount is routine, and no duplicate or coding flag is present.

**CLM-4.2** ESCALATE whenever risk is HIGH, when required prior authorization is
missing, when a duplicate is suspected, or when the model's confidence is below
0.6. A human always reviews these.

**CLM-4.3** DENY only where a benefit is explicitly excluded from the member's
plan. When in doubt, ESCALATE rather than DENY.
