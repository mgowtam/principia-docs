#!/usr/bin/env python3
"""Enrich raw FastAPI OpenAPI exports into the docs' API-reference specs.

Why this exists: the backend schemas are typed but sparsely annotated, and
docs.principiaos.com renders request/response model tables from these specs
via Mintlify's OpenAPI generation — empty descriptions there would render an
API reference with types but no explanations. The overlay below carries the
curated wording; the backend code is never modified for docs' sake.

Regeneration recipe (run from the docs repo):

  # 1. raw exports (from the backend checkout — no server needed):
  #   cd ../principia-backend
  #   uv run python -c "import json; from app.main import create_app; json.dump(create_app().openapi(), open('/tmp/control-plane.raw.json','w'))"
  #   uv run python -c "import json; from app.eval.main import create_eval_app; json.dump(create_eval_app().openapi(), open('/tmp/evaluate.raw.json','w'))"
  # 2. enrich (this script — stdlib only):
  #   python3 scripts/enrich-openapi.py /tmp/control-plane.raw.json api-reference/openapi/control-plane.json cp
  #   python3 scripts/enrich-openapi.py /tmp/evaluate.raw.json api-reference/openapi/evaluate.json ev

Drift policy: STRICT. An overlay key that no longer matches the spec (a
renamed field, a removed endpoint) is a hard error, so stale wording can
never ship silently. Existing descriptions in the spec always win — the
overlay only fills gaps (an overlay entry may set "force": true to overwrite
an existing summary, used where two planes would otherwise generate
colliding page slugs). The `META` blocks (info + servers) are always applied
so a regeneration reproduces the committed files byte-for-byte. A small
`HIDDEN_*` set drops internal/admin-only operations (and their orphaned
schemas) from the spec before enrichment — they serve only Principia's own
tooling, never a tenant developer, so the public reference omits them.
After enriching, any field across the WHOLE registry still missing a
description is printed so the remaining gaps stay visible ($ref/anyOf-typed
fields are skipped — they resolve to the referenced schema's own table).
"""

import json
import sys

# ---------------------------------------------------------------------------
# Per-plane metadata: always applied, so the documented recipe reproduces the
# committed files exactly.
# ---------------------------------------------------------------------------

META = {
    "cp": {
        "title": "Principia Control Plane API",
        "description": (
            "Policy sets, pins, evaluator tokens, API keys, traffic samples, events, and the audit "
            "log. `/api/v1` endpoints authenticate with a `cpk_` API key "
            "(`Authorization: Bearer cpk_…`) that resolves the organization and the caller's "
            "role on the ladder `auditor` < `service` < `admin` — except the waitlist "
            "signup, which is open (an authenticated bearer gets its signup org-stamped)."
        ),
        "servers": [{"url": "https://api.principiaos.com"}],
    },
    "ev": {
        "title": "Principia Evaluator API",
        "description": (
            "Pre-execution tool-call evaluation for agents and local gateways. "
            "`/v1/evaluate` authenticates with the organization's `evt_` evaluator token "
            "(`Authorization: Bearer evt_…`); the token resolves the organization, whose "
            "pinned policy decides every verdict. The reconcile endpoints authenticate with "
            "a management token instead. Fail-closed: if policy state is unavailable, the "
            "call is denied."
        ),
        "servers": [{"url": "https://eval.principiaos.com"}],
    },
}

# ---------------------------------------------------------------------------
# Operations: (METHOD, path) -> {summary, description[, force]}
# An entry with "force": true overwrites an existing summary (used to keep
# page slugs unique across the two planes); otherwise existing summaries win.
# ---------------------------------------------------------------------------

OPS_CP = {
    # -- health ---------------------------------------------------------------
    ("GET", "/health"): {
        "summary": "Liveness",
        "description": "Unauthenticated liveness probe. Answers 200 while the process is up.",
    },
    ("GET", "/health/db"): {
        "summary": "Database liveness",
        "description": "Unauthenticated. Verifies the database connection.",
    },
    ("GET", "/health/deps"): {
        "summary": "Readiness",
        "description": "Unauthenticated readiness: dependency reachability only — never tenant data, never key material.",
    },
    # -- traffic samples ----------------------------
    ("POST", "/api/v1/traffic-samples"): {
        "summary": "Ingest a traffic sample",
        "description": "Registers a traffic sample and computes its day-one data-quality profile: tool histogram, per-tool argument shapes, and a quarantine report that accounts for every refused line.",
    },
    ("GET", "/api/v1/traffic-samples"): {
        "summary": "List traffic samples",
        "description": "Summaries only — counts and dates. The full profile lives on the detail endpoint; a list that carried histograms would move megabytes to render a table.",
    },
    ("GET", "/api/v1/traffic-samples/{traffic_sample_id}"): {
        "summary": "Get a traffic sample",
        "description": "The full day-one data-quality profile: tool histogram, argument shapes, and the quarantine report.",
    },
    # -- policy sets ----------------------------------------------------------
    ("POST", "/api/v1/policy-sets"): {
        "summary": "Submit a policy set",
        "description": "Registers a version from three authoring files (domain model, policy, rulebook), runs the three policy checks (compile, mapping lint, traceability), and stores their results verbatim. The version starts as a draft.",
    },
    ("GET", "/api/v1/policy-sets"): {
        "summary": "List policy sets",
        "description": "Versions without their check results (list views).",
    },
    ("GET", "/api/v1/policy-sets/{version}"): {
        "summary": "Get a policy set",
        "description": "One version including the stored results of its three policy checks.",
    },
    ("POST", "/api/v1/policy-sets/{version}:approve"): {
        "summary": "Approve a version",
        "description": "Approves the version and pins its compiled policy: a new row is appended to the organization's pin history. Effective on the data plane at its next reload or restart.",
    },
    ("POST", "/api/v1/policy-sets/{version}:reject"): {
        "summary": "Reject a version",
        "description": "Records the rejection (with review notes) and ends the version's lifecycle without pinning.",
    },
    ("POST", "/api/v1/policy-sets/{version}:retire"): {
        "summary": "Retire a version",
        "description": "Retires a previously approved version.",
    },
    ("POST", "/api/v1/policy-sets/{version}:pin"): {
        "summary": "Pin a compiled policy",
        "description": "Appends a new row to the organization's append-only pin history; the newest row is what the data plane serves. Effective at the evaluator's next reload or restart.",
    },
    ("GET", "/api/v1/policy-pins"): {
        "summary": "List the pin history",
        "description": "The append-only pin history (FR-C13). The newest row is current.",
    },
    # -- events ---------------------------------------------------------------
    ("POST", "/api/v1/events"): {
        "summary": "Emit an onboarding event",
        "description": "Records one onboarding stage for the organization.",
    },
    ("GET", "/api/v1/events"): {
        "summary": "List onboarding events",
        "description": "The organization's recorded onboarding stages.",
    },
    ("GET", "/api/v1/events/ttfe"): {
        "summary": "Time-to-first-evidence",
        "description": "TTFE measured from the onboarding-events ledger (NFR-C1) — never estimated.",
    },
    # -- credentials ----------------------------------------------------------
    ("POST", "/api/v1/evaluator-tokens"): {
        "summary": "Mint an evaluator token",
        "description": "Creates an `evt_` evaluator token for the organization. Requires the `admin` role (`service` is rejected). The full token — 93 characters, `evt_<24hex>_<64hex>` — appears exactly once in this response and is never recoverable. Store it immediately and completely; the id-only head alone is not a credential.",
    },
    ("DELETE", "/api/v1/evaluator-tokens/{token_id}"): {
        "summary": "Revoke an evaluator token",
        "description": "Revocation propagates to the data plane within the token cache TTL (~30 seconds).",
    },
    ("POST", "/api/v1/api-keys"): {
        "summary": "Issue an API key",
        "description": "Creates a `cpk_` API key. The full key appears exactly once in this response and is never recoverable.",
    },
    ("DELETE", "/api/v1/api-keys/{key_id}"): {
        "summary": "Revoke an API key",
        "description": "Revoked keys stop authenticating immediately.",
    },
    # -- audit --------------------------------------------------------------------
    ("GET", "/api/v1/audit-log"): {
        "summary": "Read the audit trail",
        "description": "Principal, action, and target for every privileged action in the organization.",
    },
    # -- waitlist ---------------------------------------------------------------
    # (POST only — the admin demand summary is an internal surface, dropped by HIDDEN_OPS.)
    ("POST", "/api/v1/waitlist"): {
        "summary": "Join the waitlist",
        "description": "Idempotent per email — `created` or `exists`. The org id is stamped only from a verified bearer; the body cannot set one.",
    },
}

OPS_EV = {
    # Health summaries are forced: identical summaries in both planes would
    # generate colliding Mintlify page slugs under /api-reference/health/.
    ("GET", "/health"): {
        "summary": "Evaluator liveness",
        "description": "Unauthenticated liveness probe.",
        "force": True,
    },
    ("GET", "/health/db"): {
        "summary": "Evaluator Postgres reachability",
        "description": "Unauthenticated. The database is the evaluator's only required dependency — policies and tokens load from it.",
        "force": True,
    },
    ("GET", "/health/deps"): {
        "summary": "Evaluator readiness",
        "description": "Unauthenticated readiness: database, management token, and KPI-outbox state. Never any tenant data, never any token material.",
        "force": True,
    },
    ("POST", "/v1/evaluate"): {
        "summary": "Evaluate a tool call before execution",
        "description": "The data plane's one decision endpoint: resolves the organization from the `evt_` bearer, loads its pinned compiled policy, and returns `allow` or `deny` with a reason and a machine-actionable corrective step. `policy_digest` is the content-addressed replay anchor receipts stamp verbatim. Fail-closed: if policy state is unavailable the call is denied (`evaluator_unavailable`), never allowed. On allows, `outcome` distinguishes a decided call (`pass`) from an unconstrained one (`not-applicable`); denies are always decided.",
    },
    ("GET", "/v1/compiled-policies"): {
        "summary": "Reconcile: pinned vs loaded",
        "description": "Management-token protected. One row per organization the index holds an answer for (including cached no-pin rows): the digest currently pinned versus the digest this evaluator has loaded — the drift detector between control plane and data plane.",
    },
    ("POST", "/v1/compiled-policies:reload"): {
        "summary": "Reload an organization's compiled policy",
        "description": "Management-token protected. Force-refreshes one named organization's policy from the database (409 if its pin changed mid-flight, 404 if unknown) and rebuilds its cache entry — the immediate path for an `:approve`/`:pin` to become effective; the cache TTLs are the eventual one.",
    },
}

# ---------------------------------------------------------------------------
# Schema-level descriptions, for models whose docstring is absent from the
# spec. Existing spec descriptions always win.
# ---------------------------------------------------------------------------

SCHEMAS_CP = {
    "AuditLogResponse": "One privileged action in the organization's audit trail.",
    "EmitEventRequest": "One onboarding stage to record.",
    "OnboardingEventResponse": "A recorded onboarding stage.",
    "EvaluatorTokenResponse": "An evaluator token's metadata. No hash, no secret.",
    "EvaluatorTokenCreatedResponse": "The one response that ever carries the evaluator token itself.",
    "LifecycleResponse": "A policy-set version after a lifecycle action (`:approve`/`:reject`/`:retire`).",
    "HTTPValidationError": "A 422 validation failure.",
    "ValidationError": "One validation error: where it happened (`loc`), the rule (`type`), and the offending `input`.",
}

SCHEMAS_EV = {
    "ReloadRequest": "Which organization's policy to force-refresh.",
    "ReloadedRow": "The organization's cache entry after the reload.",
}

# The acting principal on control-plane rows: a `cpk_` API key or a WorkOS
# human (deps.py: `cpk_<key_id>` for a key, `wos_<user_id>` for a human).
_ACTOR = "The acting principal — a `cpk_kid_…` key prefix or a `wos_<user_id>` WorkOS human."

# ---------------------------------------------------------------------------
# Field descriptions: schema -> {field: description}. Only fills fields the
# spec leaves undescribed; existing field descriptions win.
# ---------------------------------------------------------------------------

FIELDS_CP = {
    "TrafficSampleSummary": {
        "id": "The traffic sample's identifier.",
        "digest": "Digest of the ingested source; content-addresses the sample.",
        "source": "Provenance label of the ingested sample.",
        "partner_label": "Optional human label supplied at ingest.",
        "n_calls": "Number of calls in the sample.",
        "n_quarantined": "Lines refused at ingest — each accounted for in the quarantine report.",
        "time_start": "Earliest call timestamp in the sample (absent when it carries none).",
        "time_end": "Latest call timestamp in the sample (absent when it carries none).",
        "created_at": "When the sample was registered.",
    },
    "TrafficSampleResponse": {
        "id": "The traffic sample's identifier.",
        "digest": "Digest of the ingested source; content-addresses the sample.",
        "source": "Provenance label of the ingested sample.",
        "partner_label": "Optional human label supplied at ingest.",
        "n_calls": "Number of calls in the sample.",
        "n_quarantined": "Lines refused at ingest — each accounted for in the quarantine report.",
        "quarantine_report": "Per-reason counts, the refused lines (up to a cap), and whether the list was truncated — every refused line is accounted for.",
        "tool_histogram": "Tool name → call count.",
        "time_start": "Earliest call timestamp in the sample (absent when it carries none).",
        "time_end": "Latest call timestamp in the sample (absent when it carries none).",
        "argument_shapes": "tool → parameter path → {types, present, of} — the observed shapes the mapping-lint check uses to verify policy sources against observed calls.",
        "created_at": "When the sample was registered.",
    },
    "PolicySetSummary": {
        "id": "The policy set's identifier.",
        "version": "The organization-scoped version number.",
        "status": "Lifecycle state (`draft`/`approved`/`rejected`/`retired`), advanced by the `:approve`/`:reject`/`:retire` actions. Pinning is tracked separately in the pin history.",
        "label": "Human label given at submission.",
        "traffic_sample_id": "The traffic sample this version was authored against, if any.",
        "parts": "The three authoring-file digests — ids of vaulted, content-addressed files.",
        "policy_checks_digest": "Digest over the stored policy-check results.",
        "checks_passed": "Whether all three policy checks passed at submission.",
        "compiled_policy_digest": "Digest of the compiled policy — the pin anchor once compiled.",
        "review_notes": "Reviewer notes, set at approval or rejection.",
        "created_by": _ACTOR,
        "created_at": "When the version was submitted.",
        "approved_by": _ACTOR,
        "approved_at": "When the version was approved, if approved.",
    },
    "PolicySetResponse": {
        "id": "The policy set's identifier.",
        "version": "The organization-scoped version number.",
        "status": "Lifecycle state (`draft`/`approved`/`rejected`/`retired`), advanced by the `:approve`/`:reject`/`:retire` actions.",
        "label": "Human label given at submission.",
        "traffic_sample_id": "The traffic sample this version was authored against, if any.",
        "parts": "The three authoring-file digests.",
        "policy_checks_digest": "Digest over the stored policy-check results.",
        "checks_passed": "Whether all three policy checks passed at submission.",
        "compiled_policy_digest": "Digest of the compiled policy — the pin anchor once compiled.",
        "review_notes": "Reviewer notes, set at approval or rejection.",
        "created_by": _ACTOR,
        "created_at": "When the version was submitted.",
        "approved_by": _ACTOR,
        "approved_at": "When the version was approved, if approved.",
    },
    "PolicySetParts": {
        "domain_model_digest": "The domain model file's digest.",
        "policy_digest": "The policy file's digest.",
        "rulebook_digest": "The rulebook file's digest, if the version shipped one.",
    },
    "LifecycleResponse": {
        "id": "The policy set's identifier.",
        "version": "The organization-scoped version number.",
        "status": "The lifecycle state after the action.",
        "compiled_policy_digest": "Digest of the compiled policy, once compiled.",
        "review_notes": "Reviewer notes recorded with the action.",
        "approved_by": _ACTOR,
        "approved_at": "When the version was approved, if approved.",
    },
    "ApproveResponse": {
        "id": "The policy set's identifier.",
        "version": "The organization-scoped version number.",
        "status": "The lifecycle state after approval.",
        "compiled_policy_digest": "Digest of the compiled policy that was pinned.",
        "review_notes": "Reviewer notes recorded with the approval.",
        "approved_by": _ACTOR,
        "approved_at": "When the version was approved.",
        "pinned": "True — `:approve` also pins the compiled policy.",
        "note": "When the pin takes effect on the data plane.",
    },
    "PolicyPinResponse": {
        "id": "The pin row's identifier.",
        "organization": "The organization the pin belongs to (the wire name; the row column is `org_id`).",
        "compiled_policy_digest": "The pinned compiled policy's digest — the content address the data plane serves.",
        "policy_set_version": "The policy-set version the compiled policy came from.",
        "pinned_by": _ACTOR,
        "pinned_at": "When the pin row was appended.",
    },
    "PinResponse": {
        "id": "The pin row's identifier.",
        "organization": "The organization the pin belongs to (the wire name; the row column is `org_id`).",
        "compiled_policy_digest": "The pinned compiled policy's digest — the content address the data plane serves.",
        "policy_set_version": "The policy-set version the compiled policy came from.",
        "pinned_by": _ACTOR,
        "pinned_at": "When the pin row was appended.",
        "note": "When the pin takes effect on the data plane.",
    },
    "Body_ingest_traffic_sample_api_v1_traffic_samples_post": {
        "partner_label": "Optional label for the sample, shown in list views.",
    },
    "Body_submit_api_v1_policy_sets_post": {
        "label": "Human label for the version.",
    },
    "EmitEventRequest": {
        "stage": "The onboarding stage being recorded.",
        "meta": "Free-form metadata for the stage.",
    },
    "OnboardingEventResponse": {
        "id": "The event's identifier.",
        "stage": "The recorded onboarding stage.",
        "meta": "Free-form metadata recorded with the stage.",
        "emitted_by": "What emitted the event.",
        "at": "When the event was recorded.",
    },
    "TtfeResponse": {
        "days": "Time-to-first-evidence in days — measured from the onboarding-events ledger, never estimated.",
        "seconds": "The same measurement in seconds.",
        "from_stage": "The onboarding stage the clock started at.",
        "to_stage": "The stage that stopped the clock.",
        "docs_received_at": "When the docs stage was recorded.",
        "pack_signed_at": "When the signed pack stage was recorded.",
    },
    "EvaluatorTokenResponse": {
        "id": "The token's public id (`evt_<24hex>`) — the row its hash is stored under.",
        "created_at": "When the token was minted.",
        "revoked_at": "When the token was revoked, if revoked. Revocation propagates to the data plane within ~30 seconds.",
    },
    "EvaluatorTokenCreatedResponse": {
        "id": "The token's public id (`evt_<24hex>`).",
        "token": "The full evaluator token — 93 characters, `evt_<24hex>_<64hex>`. Shown once; not recoverable. Copy it whole: the id-only head alone is not a credential.",
        "organization": "The organization the token authenticates.",
        "created_at": "When the token was minted.",
        "revoked_at": "Always `null` on a fresh mint.",
    },
    "ApiKeyResponse": {
        "id": "The key row's identifier.",
        "key_id": "The public key prefix (`kid_<16hex>`) — what requests are looked up by and what audit rows name a key actor by.",
        "role": "The key's role on the ladder `auditor` < `service` < `admin`.",
        "created_by": _ACTOR,
        "created_at": "When the key was issued.",
        "last_used_at": "Last authentication, refreshed off the request path and throttled to about once a minute — a recent call may not advance it immediately.",
        "revoked_at": "When the key was revoked, if revoked.",
    },
    "ApiKeyCreatedResponse": {
        "id": "The key row's identifier.",
        "key_id": "The public key prefix (`kid_<16hex>`).",
        "key": "The full API key — `cpk_kid_<16hex>_<64hex>`. Shown once; not recoverable.",
        "role": "The key's role on the ladder `auditor` < `service` < `admin`.",
        "created_by": _ACTOR,
        "created_at": "When the key was issued.",
        "last_used_at": "Last authentication, refreshed off the request path and throttled to about once a minute.",
        "revoked_at": "Always `null` on a fresh mint.",
    },
    "AuditLogResponse": {
        "id": "The audit row's identifier.",
        "actor": _ACTOR + " Never any secret material.",
        "action": "What was done.",
        "target": "What it was done to.",
        "details": "Action-specific details.",
        "at": "When the action happened.",
    },
    "SigningKeyStatus": {
        "configured": "Whether a pack-signing key is configured. Never any key material.",
        "required": "Whether a signing key is required in this environment.",
    },
    "HealthDepsResponse": {
        "status": "Overall readiness.",
        "object_store": "Object-store reachability.",
        "signing_key": "Whether a pack-signing key is configured — never any key material.",
    },
    "HTTPValidationError": {
        "detail": "The validation errors (422).",
    },
    "ValidationError": {
        "loc": "Where the error happened — `body`/`query`/`path` plus the path to the offending field.",
        "msg": "Human-readable error message.",
        "type": "The validation rule that failed.",
        "input": "The offending input value.",
        "ctx": "Extra context for the failure, when present.",
    },
    "WaitlistSignupRequest": {
        "email": "The signup address — lowercased on accept; must be a valid email (≤254 characters).",
        "source": "Lowercase origin tag, optionally naming a pricing tier (`pricing_page:team`); ≤64 characters. Defaults to `web`.",
    },
    "WaitlistSignupResponse": {
        "email": "The signup address, normalized.",
        "source": "The origin tag.",
        "org_id": "The organization stamped from a verified bearer, if the signup was authenticated.",
        "created_at": "When the signup was recorded.",
        "status": "`created` or `exists` — the endpoint is idempotent per email.",
    },
    "LifecycleRequest": {
        "notes": "Optional review notes recorded with the action (§8.3).",
    },
}

FIELDS_EV = {
    "Identity": {
        "vendor": "The calling gateway's vendor (the shipped CLI uses `principia-cli`).",
        "organization": "Rides along for the receipt; the authenticated organization comes from the token, never from here.",
        "agent": "The agent host (e.g. `claude-code`, `openclaw`).",
        "session": "Session identifier for receipt attribution.",
        "claims": "Extra claims — the engine reads `business_unit_id` (selects the policy's business-unit rows; `personal` when absent), `occurred_at` (ISO-8601; historical replays declare the moment, live callers omit it), and `run_label` (groups a scheduled run's attempts in the session chain). Any other claims ride along into receipts unread.",
    },
    "RequestMeta": {
        "method": "Method of the call the agent is about to make.",
        "host": "Target host.",
        "path": "Target path.",
        "query": "Query string, if any.",
        "body_sha256": "Digest of the outgoing body, when known.",
        "body_size": "Body size in bytes, when known.",
        "digest": "Gateway-computed digest of the whole request.",
        "tool": "The tool about to execute (e.g. `exec`, `web_fetch`).",
    },
    "EvaluateRequest": {
        "identity": "Who is calling, as the gateway verified it.",
        "request": "What is about to happen.",
        "arguments": "The tool's arguments, verbatim as the gateway forwards them (oversized argument sets are faulted, not evaluated).",
    },
    "EvaluateResponse": {
        "verdict": "`allow` or `deny`.",
        "rule": "The deciding signal on a deny: a failed policy signal or a fault code (`no_policy_pinned` when nothing is pinned). Always absent on allows — see `outcome`.",
        "reason": "Human-readable reason, rendered to the agent.",
        "corrective_action": "Machine-actionable corrective step the agent can take within policy on a deny.",
        "policy_version": "The policy-set version that served the verdict (the human review unit). Absent only on the `no_policy_pinned` denial.",
        "policy_digest": "The content-addressed replay anchor, stamped verbatim as stored. Absent only on the `no_policy_pinned` denial.",
        "outcome": "Coverage field on allows: `pass` when a policy row decided the call, `not-applicable` when none did. Denies carry no outcome — they are always decided.",
    },
    "EvalDepsResponse": {
        "status": "Overall readiness.",
        "database": "Database reachability — the evaluator's only required dependency (policies and tokens load from it).",
        "management_token": "Whether the reconcile management token is configured — the reconcile endpoints 401 without it.",
        "outbox": "KPI outbox drain state: buffered and dropped counts. Telemetry health, not evidence.",
    },
    "ManagementTokenStatus": {
        "configured": "Whether a reconcile management token is configured. Never any material.",
        "required": "True — the reconcile endpoints 401 without it.",
    },
    "OutboxStatus": {
        "size": "Events currently buffered in the bounded queue.",
        "dropped": "Events the bounded queue dropped — the telemetry-loss signal the best-effort drain would otherwise hide.",
    },
    "ReconcileRow": {
        "organization": "The organization's id.",
        "pinned_digest": "What the organization currently pins on the control plane.",
        "loaded_digest": "What this evaluator has in memory.",
        "policy_version": "The loaded policy's policy-set version.",
        "n_rows": "Compiled rows loaded for the organization.",
        "loaded_at": "When this evaluator loaded the policy.",
    },
    "ReloadRequest": {
        "organization": "The organization whose policy to force-refresh (1–64 characters).",
        "compiled_policy_digest": "The digest the caller believes is pinned — a mid-flight pin change is a 409.",
    },
    "ReloadedRow": {
        "organization": "The organization's id.",
        "compiled_policy_digest": "The digest now loaded.",
        "policy_version": "The loaded policy's policy-set version.",
        "n_rows": "Compiled rows loaded for the organization.",
        "loaded_at": "When the reload completed.",
    },
    "HTTPValidationError": {
        "detail": "The validation errors (422).",
    },
    "ValidationError": {
        "loc": "Where the error happened — `body`/`query`/`path` plus the path to the offending field.",
        "msg": "Human-readable error message.",
        "type": "The validation rule that failed.",
        "input": "The offending input value.",
        "ctx": "Extra context for the failure, when present.",
    },
}

PLANES = {
    "cp": (OPS_CP, SCHEMAS_CP, FIELDS_CP),
    "ev": (OPS_EV, SCHEMAS_EV, FIELDS_EV),
}

# ---------------------------------------------------------------------------
# Internal surfaces, kept OUT of the public reference: dropped from the spec
# before enrichment. These endpoints serve only Principia's own tooling —
# the webapp server's self-serve provisioning call (WorkOS user token) and
# the admin-only waitlist demand summary — never a tenant developer, so the
# docs omit them. Lenient by design: if the backend renames or removes an
# internal route the drop simply stops matching; the strict drift policy
# governs the overlay, which carries no entries for hidden operations.
# ---------------------------------------------------------------------------

HIDDEN_OPS = {
    "cp": {
        ("POST", "/api/v1/self-serve/workspace"),
        ("GET", "/api/v1/waitlist"),
    },
}

# Schemas orphaned by the hidden operations (no documented operation references them).
HIDDEN_SCHEMAS = {
    "cp": {
        "SelfServeProvisionRequest",
        "SelfServeOrganizationResponse",
        "WaitlistSummaryResponse",
    },
}


def enrich(raw_path: str, out_path: str, plane: str) -> None:
    OPS, SCHEMAS, FIELDS = PLANES[plane]
    meta = META[plane]
    with open(raw_path) as f:
        spec = json.load(f)

    # Internal/admin-only surfaces: dropped before enrichment so the public
    # reference never renders them (see HIDDEN_OPS above).
    paths = spec.get("paths", {})
    for method, path in sorted(HIDDEN_OPS.get(plane, ())):
        op = paths.get(path)
        if op is not None:
            op.pop(method.lower(), None)
            if not op:
                del paths[path]
    schemas = spec.get("components", {}).get("schemas", {})
    for name in HIDDEN_SCHEMAS.get(plane, ()):
        schemas.pop(name, None)

    # Metadata: always applied so the recipe reproduces the committed files.
    spec["info"]["title"] = meta["title"]
    spec["info"]["description"] = meta["description"]
    spec["servers"] = meta["servers"]

    # Operations: existing descriptions and summaries win unless forced.
    seen_ops = set()
    for path, methods in spec.get("paths", {}).items():
        for method, op in methods.items():
            key = (method.upper(), path)
            overlay = OPS.get(key)
            if overlay is None:
                continue
            seen_ops.add(key)
            if overlay.get("force") or not op.get("summary"):
                op["summary"] = overlay["summary"]
            if not op.get("description"):
                op["description"] = overlay["description"]
    missing_ops = sorted(f"{m} {p}" for (m, p) in OPS if (m, p) not in seen_ops)
    if missing_ops:
        sys.exit(f"OVERLAY DRIFT — these overlay operations match nothing in the spec:\n  " + "\n  ".join(missing_ops))

    # Schema-level descriptions: existing wins.
    schemas = spec.get("components", {}).get("schemas", {})
    for name, desc in SCHEMAS.items():
        if name not in schemas:
            sys.exit(f"OVERLAY DRIFT — schema '{name}' is not in the spec.")
        if not schemas[name].get("description"):
            schemas[name]["description"] = desc

    # Field descriptions: existing wins; report anything still undescribed.
    for name, fields in FIELDS.items():
        schema = schemas.get(name)
        if schema is None:
            sys.exit(f"OVERLAY DRIFT — schema '{name}' is not in the spec.")
        props = schema.get("properties", {})
        unknown = set(fields) - set(props)
        if unknown:
            sys.exit(f"OVERLAY DRIFT — schema '{name}' has no fields {sorted(unknown)}.")
        for prop, desc in fields.items():
            if not props[prop].get("description"):
                props[prop]["description"] = desc

    # Whole-registry gap report: every property without a description, across
    # every schema in the spec (not just the overlay's). $ref/anyOf-typed
    # fields resolve to the referenced schema's own table — skipped.
    still_missing = []
    for name, schema in schemas.items():
        for prop, body in (schema.get("properties") or {}).items():
            if not body.get("description") and "$ref" not in body and "anyOf" not in body:
                still_missing.append(f"{name}.{prop}")

    with open(out_path, "w") as f:
        json.dump(spec, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"[{plane}] {out_path}: enriched {len(seen_ops)}/{len(OPS)} operations, {sum(len(v) for v in FIELDS.values())} field descriptions")
    if still_missing:
        print(f"  fields still undescribed: {', '.join(still_missing)}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("usage: enrich-openapi.py <raw.json> <out.json> <cp|ev>")
    enrich(sys.argv[1], sys.argv[2], sys.argv[3])
