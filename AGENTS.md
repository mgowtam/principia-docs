> If you can run shell commands, run `mint instructions` before any Mintlify
> task. It prints current guidance for this CLI version.
>
> If `mint` is not installed or says "Unknown command", run `npx mint@latest instructions`.

# Documentation project instructions

## About this project

- Public developer documentation for **Principia** — the deterministic
  policy and receipts layer outside the AI agent (`principiaos.com`)
- Built on [Mintlify](https://mintlify.com); pages are MDX with YAML
  frontmatter; configuration lives in `docs.json` (schema `version: 2`)
- Target domain: `docs.principiaos.com`

## Product terminology (use exactly)

- **Principia** — the product. Never "the Principia platform service".
- **Control plane** — the authoring/admin API (`cpk_` keys, policy sets,
  approval, pins, audit). Base: `api.principiaos.com`
- **Enforcement plane / evaluator** — `POST /v1/evaluate`, `evt_` tokens.
  Base: `eval.principiaos.com`
- **exgress** — the open-source egress gateway (github.com/exgress/exgress)
- **agent-kit / the `principia` CLI** — local-agent enforcement (Claude Code
  plugin + OpenClaw adapter)
- **Policy chain** — `files → policy_sets → compiled_policies → policy_pins`
- **Pin** — verb and noun: appending a pin row makes a compiled policy
  current. "Pinned", never "deployed"
- **Receipt** — every verdict's tamper-evident record
- **Pack** — a small named policy (starter packs); the `principia packs`
  command is upcoming — mark it as coming, never as shipped
- **Shadow mode** — monitor-only, labels itself, strictly local
- A deny carries a **corrective action** (compliant retry or named
  escalation) — never just "blocked"

## Non-negotiable content boundaries

- **Never** publish internal credentials, org ids, environment ids, or
  anything from `principia-backend/docs/workos-rbac.md`
- **Never** copy from internal PRDs/design docs (`onboarding-*`,
  `exgress-inc1-prd-archive`): no FR-IDs, no §-references, no build-status
  ledgers, no customer names
- Claims must be durable: no test counts, no dates-only-true statements.
  "Implemented" means the shipped behavior, not repo history
- The agent-kit repo and Homebrew tap are public — `brew install
  principiaos/tap/principia` is the primary install path; source builds
  clone `github.com/PrincipiaOS/principia-agent-kit`. Never say the repo
  is private or ask readers to "request access"

## Style preferences

- Active voice, second person ("you")
- Lead with the threat/problem, then the mechanism — match the marketing
  site's voice (principia-ai repo) without copying its copy
- Honest boundaries are a feature: state what v0.1 does NOT do (Bash
  unclassified, pinning via API today) plainly
- Code formatting for file names, commands, paths; sentence case headings

## Verification before committing

1. `mint dev` (or `npx mint@latest dev`) — site builds, no broken links
2. Check every internal link resolves and every external link is meant to
   be public
3. `git push` to `main` deploys automatically once the Mintlify GitHub app
   is connected
