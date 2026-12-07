# AGENTS.md

Rules for any agent working in this repository.

## Working rules

- Work in phases (see [docs/PRD.md](docs/PRD.md#release-plan)); stop for owner approval at each phase gate.
- Contract first: change `api/openapi.yaml` in its own commit before the handlers.
- Never invent results. Every number comes from a run you executed, with the command next to it; otherwise write `TBD`.
- Accepted risks are written as "accepting <risk> because <reason>".
- Never commit documents, datasets, generated reports or API keys (see `.gitignore`).
- Money is `Decimal`, never `float`.
- Logs never contain document content or account numbers.
- Run `make check` before claiming work is done.

<!-- design-docs:start (managed by the design-docs skill; edit outside these markers) -->
## Design docs and decisions

- Before changing code, configuration, infrastructure or docs, read the ADR index at `docs/adr/README.md` and any ADR related to the area you are touching. Accepted ADRs are binding.
- If a requested change conflicts with an Accepted ADR, the TSD or the PRD, **stop and ask the user before writing anything.** Name the ADR or doc section, quote what it decided, and explain how the request differs.
- Never edit the decision of an Accepted ADR. To change a decision, propose a new ADR that supersedes it, and mark the old one `Superseded by NNNN` only after the user agrees.
- When a change alters behaviour, interfaces, deployment or failure handling, update the affected docs (TSD, diagrams, failure modes, runbook) in the same change.
- Do not write example or hypothetical postmortems. Postmortems record real incidents only.

| Doc | Path |
|---|---|
| ADR index | docs/adr/README.md |
| TSD | docs/TSD.md |
| PRD | docs/PRD.md |
| Failure modes | docs/failure-modes.md |
| Runbook | docs/runbook.md |
<!-- design-docs:end -->
