# Claude Code capability and efficiency audit

> Current default: the [enterprise master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md), [appdev launcher](../bin/appdev), and [staged testing policy](ENTERPRISE_STAGED_TESTING.md) take precedence. Begin with a Sonnet Brain and up to three isolated parallel development slots, on-demand QA/review, existing CI, and cooperative drain. This guide retains useful extended research; custom databases, permanent teams and additional infrastructure are optional, not startup requirements.

Date: 2026-11-28 (Europe/Rome). Scope: MSKazemi/aws-dev-pipeline, main, observed pre-audit commit `ccff7dced9a967f2386d965e9e40b68da71cad48`. Reviewed the official Claude Code documentation index, relevant CLI, orchestration, context, automation, configuration, security, usage and integration references, plus Anthropic's platform cost/intelligence guide. This is a targeted technical review of the documentation catalog, not a claim that every unrelated documentation page was exhaustively read. The installed client, account entitlements, AWS VM, actual costs and runtime behavior have not been tested.

## Executive decision (proposed)

Adopt a deterministic, event-driven controller with an on-demand Sonnet Brain and small, focused Haiku/Sonnet workers. Default to subagents for self-contained work; opt into full teams for genuinely collaborative work. Reuse Claude Code's native process management instead of implementing duplicate session machinery. Keep GitHub and a transactional local task ledger as the authoritative execution state. Existing review, tests, security, branch and merge gates remain mandatory. Do not enable advisor, ultracode, paid overage, extra AWS provisioning or additional high-cost models automatically.

Repository gap: the inspected root contained the master prompt, README and four guides, with no open issues or pull requests returned. The repository currently documents the intended workflow, not an installed supervisor or tested policy. Main was reported unprotected; target application branch policies must be inspected individually. Projects V2 and milestones not verified. Do not infer the target application's backlog from this prompt repository.

## 1. Select the execution mechanism, not only the model

| Mechanism | Use in this project | Decision / constraint |
| --- | --- | --- |
| Ordinary Claude session | One cohesive task with shared context | Cheapest reasonable baseline; compare to delegation |
| Focused subagent | Narrow read, analysis, test, implementation or review packet | Default for self-contained tasks; own model, scope and context |
| Background agent session | Independent worktree/task needing separate lifecycle | Use native supervisor, job IDs and public JSON status |
| Agent teams | Interdependent modules or competing debugging hypotheses | Opt in; experimental, more context and messaging, recovery limitations |
| Dynamic workflow | Bounded fan-out/fan-in audit, independent migration, review | Save reusable script, constrain agents and verify every result |
| /goal | Finite backlog slice or testable outcome | Bounded goal; evaluator is not proof of CI success |
| /loop | Temporary checks inside a session | Prefer deterministic polling/event notifications for recurring monitoring |
| Cloud scheduled tasks (formerly routines) | Nightly triage or GitHub-triggered analysis | Preview; verify permissions, usage, cloud data boundaries first |
| Headless CLI | Bounded structured worker runs | Use exit status, schema, timeout and independent evidence |
| Agent SDK | Later Python/TypeScript integration | Verify current allowed authentication and billing before adoption |
| Channels / cross-session messaging | Notify running sessions of relevant changes | Authenticate and scope messages; never treat external content as authority |
| Claude Code plugin | Centralize reusable agents, skills, hooks and workflows | Proposed packaging target; not installed |

The cost guide reports roughly 7x token usage for teams in plan mode relative to standard sessions; this is a specific comparison, not a universal cost factor. Anthropic's platform guide finds delegation most promising for large work exceeding one context and certain routine tasks; on dependent chains a single stronger model at reduced effort may be more economical. Test all strategies on the target workload.

### Critical gotcha: team mode and isolation

With experimental agent teams enabled, a named agent launched from the lead can become a teammate, rather than a lightweight subagent. Setting isolation in an agent's frontmatter alone does not prevent this; the team launch can run in the lead's working directory. Do not assume isolated development. Verify actual worktree and branch before every writer starts; explicitly pass supported isolation at invocation or use a separately created authorized worktree. A worktree is not a security sandbox.

The current README launcher explicitly enables teams. Keep that documented option for collaboration; the proposed economy profile sets teams to zero. Settings can override environment exports, so verify effective settings and actual worker type. Do not run both controller modes against the same target simultaneously.

Sources: [parallel agents](https://code.claude.com/docs/en/agents), [agent teams](https://code.claude.com/docs/en/agent-teams), [subagents](https://code.claude.com/docs/en/sub-agents), [costs](https://code.claude.com/docs/en/costs), [model economics](https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence), [worktrees](https://code.claude.com/docs/en/worktrees).

## 2. Native session lifecycle and thin Brain controller

Use Claude Code's background session daemon if supported by the installed version/provider. Example commands to test from an authorized disposable target:

```bash
claude --version
claude auth status --text
gh auth status
claude --bg --name audit-readonly --model haiku "Read the assigned issue and summarize its acceptance criteria without modifying files."
claude agents --json --all
claude daemon status
# For an actual returned ID:
# claude logs ID
# claude attach ID
# claude respawn ID
# claude stop ID
```

The native daemon hosts independent processes and can restart unexpectedly exited sessions. It can stop idle processes, while retaining transcripts. It does not survive host shutdown with workers still running, guarantee safe replay of side effects, or reconcile GitHub task ownership. If the daemon stops on Linux, workers can terminate unless a replacement connects promptly. Background sessions share the subscription's usage limits. Do not combine --bg with -p. Trust the intended workspace once using the documented flow; scripts should fail closed on untrusted directories. Consume `claude agents --json`, not undocumented internal job files. A process state of done is not equivalent to a verified issue or PR.

Thin controller duties: receive webhook or periodic deterministic GitHub state updates; lock one controller per repository; persist SQLite claims, leases, worktree/base/head SHAs, worker ID, model, stage, attempts and next action; dispatch only eligible scoped tasks; verify artifacts/checks; recover stale workers without duplicate writes; serialize integration; preserve explicit stop and spending limits. Use systemd for the application controller lifecycle if authorized, not a competing implementation of Claude's native session daemon. Retain headless CLI as an alternative adapter for bounded batch work.

Native cross-session messaging can exchange short coordination messages and idle notifications. Prefer structured result files/events and GitHub records over model-written chat for durable scheduling. Never message unrelated repos or attach secrets. Channels are preview, require supported Anthropic authentication and an open session; validate incoming webhooks and deduplicate event IDs. A direct GitHub webhook/CLI reconciliation loop may be simpler.

Sources: [agent view and daemon](https://code.claude.com/docs/en/agent-view), [cross-session messaging](https://code.claude.com/docs/en/cross-session-messaging), [channels](https://code.claude.com/docs/en/channels).

## 3. Finite continuous work: goal, workflows and hooks

For a supervised first run, start with the master prompt and use a finite goal such as:
```text
/goal Finish the currently eligible issues in the selected milestone, run all required tests and independent reviews, merge only verified eligible PRs, and report any blockers with evidence.
```
A goal evaluates completion after turns with a separate small model, can retry or pause, and may clear on unrecoverable errors. It works in print mode too. It is not a permission mode or an always-running service. Keep exact test/merge evidence checks independent of the model evaluator. A Stop hook can enforce deterministic progress/exit conditions without an extra evaluator when the state is machine-checkable. Do not add a competing unconditional Stop hook to a goal loop.

Dynamic workflows use JavaScript orchestration, can be stored in .claude/workflows, and support structured subagent results. Pilot a small read-only diff audit or independent migration slice; use /workflows to inspect token usage and /workflow-authoring (where available) for the actual script API. Treat null/failed/partial outputs as incomplete rather than dropping them and reporting success. Cap fan-out and retries. The workflow size guideline is not a hard usage budget, and auto-restarted agents can leave file changes behind. Do not use ultracode or large speculative workflows by default. Some paused workflows require relaunch; do not assume recovery across session termination.

Use command hooks for mechanically checkable rules, rather than another LLM call:
- SessionStart: reconcile job context and expected checkout; verify preconditions.
- PreToolUse: guard out-of-scope writes and disallowed commands. Combine with sandbox and scoped credentials; hooks are not a complete security boundary.
- PostToolUse: collect structured evidence or run fast focused checks.
- TaskCompleted: reject missing acceptance evidence; avoid rerunning a full test suite on every state update.
- SubagentStop / TeammateIdle / Stop: checkpoint and report; continue only when legitimate eligible work exists and within retry limits.
- WorktreeCreate / WorktreeRemove: configure isolated test environments if needed, without copying secrets automatically.

Write hooks against the current event schemas. Test exit-code behavior, timeouts, failure behavior and recursion. Preserve test exit status when summarizing logs (for shell pipelines use pipefail or capture original status); never mask a failure with a successful tail/grep. Keep complete logs privately and expose bounded, redacted excerpts to agents.

Sources: [goal](https://code.claude.com/docs/en/goal), [dynamic workflows](https://code.claude.com/docs/en/workflows), [hooks reference](https://code.claude.com/docs/en/hooks), [hooks guide](https://code.claude.com/docs/en/hooks-guide), [session schedules](https://code.claude.com/docs/en/scheduled-tasks).

## 4. Model, effort, context and cache

Recommended pilot profiles (not measured defaults):
| Work | Model | Effort / scope |
| --- | --- | --- |
| Polling, GitHub JSON, queue, test execution, merge gates | None | Deterministic commands |
| Triage, small edits, docs, log interpretation, routine QA | Haiku | Low or medium, depending on observed success |
| Complex implementation, architecture, root cause | Sonnet | Medium initially; high for difficult reasoning |
| Independent code/security review | Sonnet | Medium/high according to risk |
| Advisor | Off | Only benchmark-assisted opt-in |
| Opus / Fable, fast mode, ultracode | Off | Explicit authorization and measured need |

Explicit effort on subagent definitions avoids assuming the lead's effort propagates across different models. Avoid a global effort override that defeats role-specific settings. The documented `--fallback-model` is for model availability/overload, not failed tests or quality-driven escalation and not a way around subscription rate limits. Retain direct evidence-based Haiku-to-Sonnet escalation. Do not configure weaker fallbacks for required Sonnet review.

Prompt caching is automatic. Keep model and tool configuration stable during each packet; model switches, changes to effort or tools and compaction can incur cache misses. Use compact handoffs between unrelated tasks rather than one giant always-growing transcript. Do not disable caching or compact on every turn. Measure cache reads/writes. Keep essential CLAUDE.md short and move specialized procedures into on-demand skills; use path-specific instructions, code intelligence/LSP, targeted reads and gh CLI when available rather than broad MCP/tool output. Check /context and /skill-doctor where supported. Do not omit mandatory policy files just to save tokens.

Haiku 5.5 has higher Anthropic API pricing above 100K prompt tokens, even though its context window supports much more. Treat a 100K auto-compaction window as a pilot to evaluate; compact/reset at task boundaries before accumulating huge logs. This API threshold does not establish exact subscription quota accounting. The `--autocompact 100k` launch flag and per-model /autocompact setting are documented on current versions; older clients can differ. Compaction itself consumes usage, so watch for thrashing. Use native /clear for unrelated tasks only after persisting state. Reduce optional background recap/prompt suggestions if they consume usage; keep essential safety and recovery enabled.

Sources: [model and effort](https://code.claude.com/docs/en/model-config), [prompt caching](https://code.claude.com/docs/en/prompt-caching), [costs](https://code.claude.com/docs/en/costs), [skills](https://code.claude.com/docs/en/skills), [large codebases](https://code.claude.com/docs/en/large-codebases), [settings](https://code.claude.com/docs/en/settings-reference), [environment variables](https://code.claude.com/docs/en/env-vars).

## 5. Proposed economy launch profile

Do not overwrite existing user/project settings. This is a session-specific example for a trusted application checkout, to pilot after checking installed client help/version and scoped permissions:

```bash
cd ~/projects/my-app
claude --model sonnet --effort medium --autocompact 100k \
  --settings '{"env":{"CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS":"0","CLAUDE_CODE_DISABLE_ADVISOR_TOOL":"1"},"ultracode":false,"fastMode":false,"promptSuggestionEnabled":false}' \
  "$(cat "$HOME/projects/aws-dev-pipeline/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md")"
```

This does not launch a full team. The master prompt permits focused subagents when sufficient. Verify effective configuration and actual assigned models; managed policies can override local choices. Disable advisors explicitly because persisted user configuration may otherwise enable them. Preserve the existing team-enabled quick start as an alternative until the economy profile is benchmarked. Do not use unrestricted bypass permissions.

Example future worker definition (illustrative, not installed):
```yaml
---
name: appdev-triage
description: Classify a supplied issue, acceptance criteria, risk and dependencies; no writes.
model: haiku
effort: low
tools: Read, Grep, Glob
maxTurns: 8
---
```
Pass only relevant issue text and repository context. Use separate developer and reviewer definitions with task-specific tools and permissions. Do not treat a max-turn partial result as completion. Use a user-level agent definition or a trusted plugin for reusable roles. Plugin agents have different supported frontmatter (some permission, hook and MCP fields are ignored); enforce sensitive boundaries in external policy. Test each role's actual permissions and model before unattended execution.

## 6. Headless workers, safety and billing

Use the CLI print mode with structured output and bounded execution when the controller must evaluate a result:
```bash
claude -p --model haiku --effort low --max-turns 8 \
  --permission-mode dontAsk --allowedTools "Read,Grep,Glob" \
  --output-format json \
  --json-schema '{"type":"object","properties":{"summary":{"type":"string"},"blockers":{"type":"array","items":{"type":"string"}}},"required":["summary","blockers"],"additionalProperties":false}' \
  "Read the supplied issue context and report its acceptance criteria and blockers. Do not modify files."
```
Run in a sandbox with genuinely read-only repository access; allowedTools auto-approves listed tools but is not by itself a complete tool allowlist. Use an explicit supported tool restriction as appropriate, scoped permission rules and external OS/credential isolation. dontAsk denies unapproved actions instead of waiting. Auto mode can reduce interruptions with a safety classifier, but has account/model support limits, may deny actions and has billing details; verify actual eligibility and permission rules. Never use global bypass to achieve autonomy. Bare mode skips automatic project instructions, hooks and agents; do not use for policy-sensitive workers.

Collect process exit status, result subtype, schema validation, exact commit and actual execution evidence. Set wall time and retries in the controller. An API-dollar max-budget flag is an estimated print-mode limit, not a reliable subscription quota cap. Continue-at-usage-limit is supported in eligible sessions (user/managed setting or --settings), not a universal daemon guarantee; checkpoint and recover without cycling accounts or auto-purchasing usage credits. Check authentication source, provider and terms for the intended CLI/SDK usage before unattended automation; do not silently substitute API credentials.

Sources: [CLI reference](https://code.claude.com/docs/en/cli-reference), [headless](https://code.claude.com/docs/en/headless), [permission modes](https://code.claude.com/docs/en/permission-modes), [sandboxing](https://code.claude.com/docs/en/sandboxing), [Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview), [auto-continue setting](https://code.claude.com/docs/en/settings-reference#autocontinueatusagelimit).

## 7. PR automation and native commands

Investigate /steward for watching an existing PR and fixing CI/review findings, /ship for a combined commit/push/review/watch workflow, /code-review for focused review, /verify and /run for observable app behavior, and /run-skill-generator to encode app-specific verification. /simplify is cleanup, not correctness review. Avoid overlapping native PR watchers and our integration controller; a fix changes the head SHA and invalidates earlier evidence. Do not enable mutating PR commands until the test repo proves scope and permissions. The command index was accessible, but the full ship-command reference could not be fetched in this audit; exact availability and billing should be verified before adoption.

Do not confuse local commands with Claude Ship organization services (Code Review, PR Steward, Claude Approvals). The latter are for Team/Enterprise organizations and are billed through additional usage credits; the docs warn that turning off credits does not stop enabled agents' charges. Do not enable them for a subscription-cost-optimized pipeline without separate authorization. Evaluate cloud scheduled tasks only where data boundaries, quotas, branch permissions and usage are acceptable.

Sources: [commands](https://code.claude.com/docs/en/commands), [Claude Ship](https://code.claude.com/docs/en/claude-ship), [cloud scheduled tasks](https://code.claude.com/docs/en/routines).

## 8. Measurement and acceptance

Track verified merged changes per subscription usage window, first-pass acceptance, review defects, failed attempts, rework, elapsed time, queue delay, active agent count, context size, input/output/cache tokens and actual models where available. Use /usage, /context, /tasks, /status, /doctor and the public CLI job status. Claude Code supports optional OpenTelemetry export for usage and activity; send only approved metrics to a local collector, avoid prompt content, secrets and unnecessary repository identifiers. Use API-equivalent estimates only as secondary diagnostics; do not present them as subscription charges or guaranteed savings.

Compare matched tasks at fixed base SHAs in disposable isolated worktrees, with identical acceptance and independent review:
A. Single Sonnet at medium (and high for difficult work).
B. Haiku focused workers, direct Sonnet escalation, no teams/advisor.
C. B plus native team mode for genuinely coupled tasks.
D. B plus advisor for a bounded moderate task.
E. B plus a scripted workflow for appropriate fan-out work.
Record real tokens/usage where exposed and count all failed and repeated work. Do not run duplicate merges. Select per task class; if data is unavailable, state uncertainty. Do not optimize throughput by lowering quality or bypassing required approvals.

Sources: [monitoring](https://code.claude.com/docs/en/monitoring-usage), [costs](https://code.claude.com/docs/en/costs), [platform optimization](https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence).

## 9. Ordered implementation backlog (proposed, not created as GitHub issues)

| Priority | Deliverable | Acceptance |
| --- | --- | --- |
| P1 | Read-only preflight and capability detection | Version, provider, target remote, policy and actual models verified; no credential disclosure or mutations |
| P1 | Economy launcher and role definitions | Subagents are actually lightweight, scoped, assigned model/effort recorded; advisor and teams off in economy mode |
| P1 | Durable controller and native session adapter | Atomic task claims, one writer, recoverable job IDs, no duplicate execution after simulated crash |
| P1 | CI/review/merge gate scripts and evidence schema | Reject stale SHA, missing checks, review/permission failures; one serialized authorized merge |
| P2 | Event-driven reconciliation and bounded goals | No LLM idle polling, handles duplicates, blockers, quota and operator stop |
| P2 | Measurement and representative evaluation | Report matched-task quality, rework, usage and wall time; missing telemetry called out |
| P2 | Reusable Claude Code plugin | Validated manifest, scoped skills/agents/hooks/workflows; clean local load, tests, no auto-install |
| P3 | Native PR watcher and cloud scheduling trials | No parallel writer, no unexpected credits or data transfer; explicit opt-in |

For packaging use [Claude Code plugin creation](https://code.claude.com/docs/en/plugins/create) and the official plugin validation/evaluation docs from the [documentation index](https://code.claude.com/docs/llms.txt). Keep this repo's existing master prompt and guides as sources until a tested runtime supersedes them. No code, infrastructure, branch protections, user settings or account billing were changed by this research audit. The proposed economy profile is documented, not installed or benchmarked.
