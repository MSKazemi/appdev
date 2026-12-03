# Cost-aware Model Routing — Haiku-first

> Current default: the [enterprise master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md), [appdev launcher](../bin/appdev), and [staged testing policy](ENTERPRISE_STAGED_TESTING.md) take precedence. Begin with a Sonnet Brain and up to three isolated parallel development slots, on-demand QA/review, existing CI, and cooperative drain. This guide retains useful extended research; custom databases, permanent teams and additional infrastructure are optional, not startup requirements.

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
claude --model sonnet "$(cat "$HOME/projects/appdev/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md")"
```

Name each model explicitly in the actual native Agent/Task tool call, not only in natural-language instructions. For new AppDev runs the admission guard requires `routine: <specific task>` with `model: haiku`, or `review:`, `complex:` or `escalation: <specific reason>` with `model: sonnet`. Independent semantic review must use Sonnet; routine QA preparation can use Haiku. Documents that state project status, capabilities, security or approval facts are `complex:`, with each claim checked against a cited source. Do not label routine work as complex to obtain Sonnet. Tests run deterministically in the shell; do not use agents to poll CI.

#### Why the environment default is not enough

In Claude Code v2.1.251 and later, a per-invocation model alias takes precedence over the definition's model (including inherit), then the non-forced environment default, then the parent model. The force flag (v2.1.257+) removes per-invocation selection; AppDev deliberately leaves it disabled. See the official [subagent model order](https://code.claude.com/docs/en/sub-agents#choose-a-model), [environment variables](https://code.claude.com/docs/en/env-vars) and [settings precedence](https://code.claude.com/docs/en/settings). AppDev sets the Haiku default and disabled force flag in the private session settings as well as the launcher environment. It never edits user/project/managed settings. A managed model allowlist or other effective override may still select another model or prevent dispatch. The guard rejects incompatible declared requests; it cannot prove the Brain's semantic risk classification or control provider resolution.

#### Live routing acceptance (issue #4)

1. Use an authorized disposable target with a small routine task and a separate review or complex task. Confirm the installed CLI version and subscription path with `appdev check`; inspect effective configuration with Claude's `/status` and `/doctor` in the intended environment if necessary. Do not export private settings or raw logs.
2. Start a new local-only run, with no paid-provider fallback. In a separate terminal run `appdev agents --watch`. Confirm a Haiku request and an observed Haiku model on the same invocation, then a Sonnet request and an observed Sonnet model on a justified review/complex invocation. If available, use `/tasks` to cross-check actual model selection in a supported interactive session.
3. Inspect the requested/observed family counts, mismatch and unknown rows. A family match compares observed evidence, not all inference or billing. A mismatch persists if several families were observed. If a requested model is not permitted, record the mismatch/blocker rather than forcing models or weakening review.
4. Verify the normal tests, drain and checkpoint contract and record only the model-selection evidence and limitations in the issue. Simulated tests establish policy and display behavior, not real provider selection or subscription savings.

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

## Optional advisor-assisted execution (research finding, not enabled by default)

Claude Code's experimental server-side advisor can consult another compatible model during a task. It is not a permanent worker, an independent PR reviewer, or a scheduler. The main model executes the task and decides when to seek guidance. The advisor receives the complete task transcript and returns advice; its input is not cached between calls. It can help on lengthy, moderately complex work where a cheap executor benefits from occasional strategic guidance.

Test a worker interactively in an authorized sandbox checkout:

```bash
claude --version
claude --model haiku --advisor sonnet
# Optional only if the owner enabled Opus:
claude --model haiku --advisor opus
```

Inside Claude Code, use `/advisor` to inspect available choices, `/advisor sonnet` to select Sonnet, and `/advisor off` to disable the advisor. Interactive selection can persist in user settings (`advisorModel`); the launch flag is session-scoped. The advisor must be compatible with the main model and allowed by account/provider settings. Subagents inherit the configured advisor subject to compatibility. Do not assume that independent team sessions inherit it; verify actual calls. Check the client version, supported provider, feature availability and startup notification. An AWS EC2 host with normal Claude subscription authentication is distinct from Amazon Bedrock, which does not currently support this feature.

### Proposed comparison profiles

| Profile | Executor / advisor | Intended work |
| --- | --- | --- |
| Economy | Haiku / off | Small deterministic or routine tasks |
| Assisted | Haiku / Sonnet | Moderately complex, bounded development |
| High-risk | Sonnet / off | Complex changes and independent semantic review |
| Exceptional (explicit opt-in) | Haiku or Sonnet / Opus | Difficult debugging and design |

Start with Economy and compare Assisted on similar work packets. Leave the existing Sonnet Brain, merge gates and independent Sonnet review unchanged. A consultation is guidance, not approval evidence. A failed implementation attempt or high-risk scope still triggers the existing direct Sonnet escalation. Do not enable a stronger advisor everywhere: consultation consumes additional usage, and each call reads the entire transcript. There is no documented hard per-session advisor-call cap in Claude Code; prompt instructions can influence timing but cannot enforce a quota. Keep tasks small, request consultation for significant uncertainty, and avoid it for trivial changes or routine polling. Consultations count toward subscription usage (or bill at advisor rates on API accounts). Never automatically change billing, opt into usage credits or enable Opus/Fable.

Measure equivalent tasks with Haiku alone, Haiku + Sonnet advisor, and Sonnet alone: first-pass acceptance, review defects, rework, elapsed time, verified merges, actual model/consultation events and available usage metrics. Record limitations and do not claim savings without measurements. If the advisor is unavailable, use normal model routing; do not lower required review quality. No advisor runtime has been tested on the owner's AWS VM.

Source checked 2026-11-28: [Claude Code advisor documentation](https://code.claude.com/docs/en/advisor) and [Claude Platform advisor tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/advisor-tool).

### Evidence review and decision (2026-11-28)

Keep advisor disabled for normal production development until a controlled benchmark demonstrates a benefit. The Sonnet Brain already supplies architecture, planning and exception handling, while independent Sonnet review is mandatory for code. An additional advisor may duplicate those functions.

Anthropic's [cost and intelligence optimization guide](https://platform.claude.com/docs/en/about-claude/models/optimizing-for-cost-and-intelligence) reports that Opus 5.5 with Fable 5.1 on an internal coding benchmark improved the score by 1.7 percentage points (within the edge of measurement noise) at approximately 2.1 times the standalone cost. On GPQA Diamond, Haiku 5.5 and Sonnet 5.5 with Opus 5.5 advisors incurred 12% and 25% additional cost, respectively, without a significant score gain; neither executor consulted the advisor. These are different model pairings and workloads, not measurements of Haiku + Sonnet in this pipeline. The platform advisor documentation also reports a positive result on older Haiku 4.5: consultation-timing guidance increased coding pass rates by roughly 7.5 points relative to default advisor guidance, not relative to Haiku alone. Benefits remain workload-dependent.

Claude Code reprocesses the advisor's entire transcript on each consultation, without advisor-side caching; its executor-side cache remains intact when toggling the advisor. The API separately offers optional advisor-side caching and per-call output limits, which should not be assumed available through the subscription CLI. Adding the tool also increases prompt overhead even when it is unused. Prefer a compact evidence handoff from Haiku to the existing Brain or a dedicated Sonnet worker for difficult decisions, or direct Sonnet execution for complex tasks. Compare lower effort where supported before adding a second model.

To explicitly prevent advisor use, including a persisted user default, launch the normal pipeline with the documented environment switch:
```bash
CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 appdev
```
For a shell setup without appdev, set that environment variable on the existing claude invocation instead. The disable switch makes /advisor unavailable in that process. For an isolated trial, start a separate worker without that switch and explicitly configure the supported advisor. Check installed model/version and authentication, and do not assume configuration propagates to separately launched sessions.

Benchmark matched tasks at fixed base commits in disposable worktrees, avoiding duplicate merges: (A) Haiku with direct Sonnet escalation, (B) Haiku + Sonnet advisor with the same escalation, (C) direct Sonnet (include an appropriate lower effort setting if supported). Include easy, moderate and complex tasks and keep independent review, test gates and task scope identical. Record completed verified tasks, attempts, defect/rework severity, wall time, advisor consultations and available usage (including /usage where supported). Compare usage per independently accepted task, not just output-token rates; account for failed attempts and review. Subscription limits are not API dollar charges, and per-task subscription usage may not be isolatable. Do not invent savings or claim optimization if telemetry is missing. Enable the advisor only for task classes with demonstrated repeatable net improvement and unchanged safety/quality gates.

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
