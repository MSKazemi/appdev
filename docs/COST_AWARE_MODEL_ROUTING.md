# Cost-aware Model Routing — Haiku-first

Status: default operating policy, not a measured cost benchmark or implemented supervisor. Updated 2026-11-28. Optimize accepted, verified changes per unit of model usage; do not optimize token price alone. Keep the existing Claude subscription and respect its usage limits and terms.

## Default allocation

| Work | First choice | Escalation |
| --- | --- | --- |
| Brain decisions and scheduling exceptions | Sonnet | Optional explicitly enabled Opus |
| Routine issue triage, status summaries, repository search | Haiku | Sonnet for ambiguous or complex scope |
| Small reversible bug fixes and clear feature slices | Haiku | Sonnet after one failed fix or risk increase |
| Cross-module design, auth, concurrency, cryptography, data integrity | Sonnet | Optional explicitly enabled Opus |
| Documentation and test scaffolding | Haiku | Sonnet for complex behavior/contracts |
| Log analysis and test failure diagnosis | Haiku | Sonnet for complex root causes |
| Independent semantic review of code changes | Sonnet | Optional explicitly enabled Opus for critical findings |
| Health checks, git/CI polling, test execution, lint, deterministic merge gates | No LLM | Ask an LLM only for exceptions |
| Routine GitHub updates | Deterministic API/CLI, Haiku for synthesis if needed | Sonnet for ambiguous cases |

Opus escalation is disabled by default. Do not switch to a paid API or create paid resources automatically. A Sonnet Brain may independently review work it did not author. Model availability does not override acceptance, security or repository approval gates.

## Dispatch and escalation

1. Determine task scope, dependencies, risk and explicit acceptance tests.
2. Select no model when a script or existing tool fully solves the task.
3. Choose Haiku for small, bounded, low-risk work; choose Sonnet from the outset for uncertain or high-risk work.
4. Escalate promptly if a Haiku implementation/fix attempt fails, the scope expands or review finds substantive defects. Include exact SHA, test evidence, attempted changes, findings and remaining uncertainty.
5. If a necessary stronger model is unavailable or the task remains blocked after bounded retries, checkpoint and continue unrelated work; do not silently downgrade.
6. Reconcile results, measure actual attempts/rework and feed that evidence into future routing.

## Claude Code setup

Start the Brain in the target application using the master prompt:

```bash
export CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
claude --model sonnet "$(cat "$HOME/projects/aws-dev-pipeline/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md")"
```

Name each model in the spawn instruction. For example: "Spawn DEV-01 on Haiku for the low-risk issue, QA on Haiku, and REVIEW on Sonnet. Use Sonnet for high-risk implementation. Execute tests with the shell; do not use agents to poll CI."

Claude Code supports model selection for teammates and custom subagents. A reusable focused subagent definition can contain the following frontmatter (illustrative, not installed by this repository):

```yaml
---
name: appdev-issue-triage
description: Summarize and classify existing issues with no repository mutations.
model: haiku
tools: Read, Grep, Glob
---
```

Provide the issue text and repository context explicitly. For live GitHub data the Brain retrieves it with authorized tools and passes only needed information. Keep read-only triage separate from development, review and merge privileges. Do not globally force Haiku: a force override can ignore explicit model selection. Verify actual model selection (for subagents, /tasks on supported versions) and check account/provider availability. Model aliases resolve according to the installed client/provider and may change. The lead remains Sonnet; routine self-contained work uses focused subagents rather than persistent teammates.

## Efficiency and recovery

- Use two developers at most initially; only start QA/review workers when work is ready. Increase concurrency based on measured throughput, not idle capacity alone.
- Keep prompts narrow, pass issue/commit references rather than full duplicated contexts, summarize long logs, and avoid repeated scans or broad broadcasts.
- Run tests, lint, CI polling and heartbeat checks with deterministic software. Prefer event-driven wakeups and bounded idle over LLM polling.
- Record requested and actual model, task class, outcome, attempts, elapsed time, verified merge SHA, regressions and available token/usage metrics. Treat unavailable telemetry as unknown. Compare on similar task types; no guaranteed cost or quota savings.
- A subscription is not unlimited usage; checkpoint when usage limits interrupt work and resume when available. Model usage can be subject to shared and model-specific limits. Do not assume multiplying agents increases total available quota.
- Never weaken test/review gates to save usage.

## References

- [Claude Code model configuration](https://code.claude.com/docs/en/model-config)
- [Agent teams and model selection](https://code.claude.com/docs/en/agent-teams)
- [Custom subagents and model selection](https://code.claude.com/docs/en/sub-agents)
