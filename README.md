# principia-docs

Public developer documentation for [Principia](https://principiaos.com) —
the deterministic policy and receipts layer outside the AI agent.

Built on [Mintlify](https://mintlify.com). Content lives as MDX in this
repo; pushes to `main` deploy automatically once the Mintlify GitHub app is
connected (dashboard.mintlify.com → Settings → GitHub App). Target domain:
`docs.principiaos.com` (custom domain, included on Mintlify's free plan).

## Local preview

```bash
npx mint@latest dev
```

View the local preview at `http://localhost:3000`. The CLI flags broken
links — fix them before committing.

## Layout

```
docs.json            # Mintlify config: nav, brand, fonts
index.mdx            # What is Principia
quickstart.mdx       # Zero → governed tool call
core-concepts/       # Semantic firewall, lifecycle, policy chain,
                     #   enforcement, receipts
api-reference/       # Control Plane API, Evaluate API
guides/              # exgress, agent-kit for Claude Code and OpenClaw
```

The rendered API specs live in `api-reference/openapi/` — regenerate them
from the backend with `scripts/enrich-openapi.py` (see its docstring).
Internal/admin-only endpoints (self-serve provisioning, the waitlist
demand summary) are dropped there and never committed.

## Content rules

See [AGENTS.md](AGENTS.md) — product terminology, the non-negotiable
boundaries (no internal credentials or PRD material), and the voice rules.
