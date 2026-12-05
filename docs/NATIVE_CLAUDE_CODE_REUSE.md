# Reuse native Claude Code capabilities

Status: compatibility review 2026-11-30 (baseline `b46ad975554171a2e9afe32cb0eb9e410e3f1e0a`); live acceptance of the review, LSP, sandbox, metrics and drain/recovery pilots on 2026-12-04 with Claude Code 2.1.336, recorded in [section 8](#8-live-acceptance-results-2026-12-04) and [issue #6](https://github.com/MSKazemi/appdev/issues/6). The launcher minimum is 2.1.261. Results hold for the tested version: check the actual installed version, feature availability, plan, effective settings and provider before relying on them.

## Design decision

AppDev should remain a small policy and lifecycle layer. Reuse native execution, code intelligence, review and telemetry, but keep the GitHub backlog, explicit Haiku/Sonnet admission, shared test lock, independent exact-head review, publication gate, pinned runtime and cooperative checkpoint. Native tools are not automatically compatible with this contract. Do not add a queue, database, language server, token parser or workflow runtime solely to duplicate Claude Code.

| Capability | Decision | Compatibility / cost |
| --- | --- | --- |
| `/goal`, foreground Agent/Task, hooks, worktrees, streaming events | Retain existing native integration | Already used by AppDev; continue measuring real behavior. |
| Native OpenTelemetry | Reuse first, metrics-only opt-in | No custom exporter; repository attribution documented from 2.1.269; no fixed per-agent attribution guarantee. |
| Native Bash sandbox | Pilot separately | Ubuntu requires bubblewrap/socat; managed strict behavior documented from 2.1.285. Sandbox does not cover all tools. |
| Official language-server plugins | Pilot one per relevant language | Local binary and plugin required; verify terminal/headless operation, diagnostics, worktree scope, processes and context. |
| `claude-code-setup`, `/doctor`, `/skill-doctor` | Reuse in separate supervised maintainer session | `/skill-doctor` requires 2.1.252 plus feature availability; setup recommender is documented read-only, doctor can offer fixes. Review suggestions before applying. |
| `pr-review-toolkit` specialist agents | Pilot one explicit Sonnet `review:` dispatch | Select the actual installed agent type, not its fan-out command; inspect permissions, hooks and model evidence. |
| `/code-review`, `/security-review`, `/simplify`, `/verify` | Reuse interactively or evaluate individually | Some commands modify files, spawn agents, run tests or use cloud execution; not substitutes for independent exact-head review. |
| `security-guidance` | Defer default activation | Upstream documents pattern checks plus additional LLM diff and SDK commit review. Verify billing, data flow and Stop hook behavior before enabling; no new API keys. |
| Dynamic workflows, `/batch`, `/ship`, scheduled/background work, agent teams | Defer inside AppDev | Alternate dispatch, retries, PR writes, caps and shutdown behavior need separate acceptance. Native workflows support `claude -p`; explicit disable flag plus existing Workflow hook denial protects the current design in depth. |

## Local-only native capability pilots

The launcher now accepts the following independently selectable options on a disposable authorized target. They request native capabilities for one pinned run, do not edit the target's settings, and are rejected with `--publish`. The default path does not request these pilots. A configured request or offline fixture is not live acceptance; `appdev status` reports requests as unverified.

```bash
# Install only after reviewing the official plugin and its version/components.
# If the official marketplace is not registered, add it with the native CLI:
# claude plugin marketplace add anthropics/claude-plugins-official
claude plugin install pr-review-toolkit@claude-plugins-official --scope local
claude plugin list
appdev start 1 --review-specialist=code-reviewer
```

Other admitted choices: `silent-failure-hunter`, `pr-test-analyzer`, `type-design-analyzer`, `comment-analyzer`. The Brain is instructed to make a direct namespaced Agent/Task call (e.g. `pr-review-toolkit:pr-test-analyzer`) with explicit Sonnet and the existing `review:` route. The guard admits only the selected namespaced specialist, not toolkit fan-out or `code-simplifier` (which can edit). This is an experimental targeted review, not a guaranteed invocation or a substitute for broader independent review. Inspect actual loaded agent name, requested/observed model, exact diff/head and evidence; record unavailable/denied/unknown as such. The guard is not a read-only filesystem boundary. Do not grant the reviewer write permission or let it publish.

```bash
# Use separate runs to isolate failure causes; no automatic installation.
appdev start 1 --native-sandbox
appdev start 1 --native-metrics
```

The sandbox pilot requires Claude Code 2.1.285+ and Linux `bwrap`/`socat` on PATH. It requests startup failure if sandbox dependencies are unavailable, no unsandboxed retries, no Bash auto-approval, and GitHub-only additional network allowlist (`github.com`, `api.github.com`). It adds one filesystem write path, the run's own scratch directory (outside the checkout), and no socket exceptions. Effective managed settings and existing restrictions can override the requests; external worktrees, Git credentials and dependency downloads may be blocked. Do not loosen a policy to finish a pilot. The metrics pilot requests native metrics-only OTLP HTTP/protobuf at `http://127.0.0.1:4318/v1/metrics`, no logs/traces/content, and no account UUID/repository labels. Supply a trusted local collector before launch and inspect inherited proxy/telemetry variables and effective managed settings; some identity attributes remain and managed settings may override the destination. The launcher does not verify reception or control the collector. No additional API credentials or inference are used by AppDev for these settings.

For language-specific code intelligence, use the native plugin installer from the disposable target after installing the appropriate language-server binary. For example `claude plugin install pyright-lsp@claude-plugins-official --scope local` for Python. Use one relevant server rather than enabling every plugin. Verify the plugin scope, binary, actual diagnostics and resource use in the target. No LSP wrapper is needed. See [plugin installation](https://code.claude.com/docs/en/plugins/install) and [namespaced plugin agents](https://code.claude.com/docs/en/plugins/components).

## 1. Native metrics, not a second monitoring stack

Start with the existing private AppDev logs for lifecycle evidence. For usage analysis, configure Claude Code's native OpenTelemetry exporter only for an authorized disposable target. The following example assumes a trusted local OTLP receiver listening on TCP 4318; it does not install or start one. Prefer the existing observability stack if available. Inspect inherited OTEL variables, managed settings and the collector configuration first; a configured managed destination can override a local one. Alternatively use the explicit `--native-metrics` local pilot above; ordinary runs do not set these telemetry variables.

```bash
# From the disposable application checkout, using an existing appdev command.
# Use a subshell so the settings do not leak into unrelated sessions.
(
  export CLAUDE_CODE_ENABLE_TELEMETRY=1
  export OTEL_METRICS_EXPORTER=otlp
  export OTEL_LOGS_EXPORTER=none
  export OTEL_TRACES_EXPORTER=none
  export OTEL_EXPORTER_OTLP_METRICS_PROTOCOL=http/protobuf
  export OTEL_EXPORTER_OTLP_METRICS_ENDPOINT=http://127.0.0.1:4318/v1/metrics
  export OTEL_METRIC_EXPORT_INTERVAL=10000
  export OTEL_METRICS_INCLUDE_ACCOUNT_UUID=false
  export OTEL_METRICS_INCLUDE_REPOSITORY=false
  export OTEL_LOG_USER_PROMPTS=0 OTEL_LOG_ASSISTANT_RESPONSES=0
  export OTEL_LOG_TOOL_DETAILS=0 OTEL_LOG_TOOL_CONTENT=0
  export OTEL_LOG_RAW_API_BODIES=0
  appdev check && appdev start 1
)
```

Metrics can still contain identity or contextual attributes. Do not export them to an unapproved endpoint; disable detailed tracing, logs and raw body collection, inspect effective configuration and inspect the received fields before any non-disposable use. For an approved private multi-repository deployment, explicitly opt in to repository labels with `OTEL_METRICS_INCLUDE_REPOSITORY=true` (2.1.269+); do not use that on confidential repositories without permission. Use a single private OTLP receiver rather than one Prometheus listener per Claude process.

Inspect `claude_code.session.count`, `claude_code.token.usage` (model and token type), `claude_code.cost.usage`, `claude_code.active_time.total`, and commit/PR counters. Cost is an estimate, not the subscription invoice or remaining quota; commit and PR counters are not evidence of accepted engineering work. Join verified GitHub outcomes to usage only when the correlation is supported. Preserve cache read/creation tokens separately. API error events and per-agent event IDs require logs/events and additional privacy review; do not promise these with a metrics-only recipe. Do not count missing metrics as zero. Check successful receipt, two distinct runs, and absent collector behavior. Disable the opt-in by exiting the subshell; do not alter managed policies.

## 2. Native sandbox pilot (Linux)

Use an isolated, disposable Linux development VM and scoped, non-production credentials. The sandbox is an additional Bash restriction, not a complete isolation boundary. Check `claude --version`, `command -v bwrap`, `command -v socat` and Claude Code's `/sandbox` dependency diagnostics in a separate supervised session. On Ubuntu follow Anthropic's AppArmor guidance; do not globally weaken kernel protections to make a test work. The upstream sandbox can require an optional seccomp component for socket blocking.

The following is a starting fragment for operator-controlled sandbox settings, not a drop-in target configuration. Use the appropriate settings scope in the official documentation. AppDev's launch excludes user settings, so a user-only sandbox configuration must not be assumed to apply. For enforced policy prefer authorized managed settings; strict managed/session settings can ignore target-level allowlist expansions. Do not overwrite any existing settings or bypass their permissions.

```json
{
  "sandbox": {
    "enabled": true,
    "failIfUnavailable": true,
    "allowUnsandboxedCommands": false,
    "autoAllowBashIfSandboxed": false
  }
}
```

Before enabling on an AppDev target, explicitly review allowed write paths (linked worktrees, Git common directory, private run state), network hosts for the permitted GitHub operations, and credential-read restrictions. Prefer narrowly scoped HTTPS authentication; do not expose an SSH agent or Docker socket merely to make Git work. The native sandbox permits reads by default; deny sensitive paths or use approved credential protection. Existing AppDev hooks, permissions and human gates remain required. Test fail-closed startup on missing dependencies, a harmless write outside the allowed directory and a disallowed host from Claude's actual Bash tool (not an operator shell), then legitimate local read/edit/test, hook invocation, drain/ack/checkpoint and recovery. Confirm ordinary commands still work without unsandboxed retries. Keep this opt-in until it passes; no blanket Bash permission or excluded commands.

## 3. Official skills and plugin acceptance

Use the official marketplace (`claude-plugins-official`) and review the exact installed version, source, licensing and plugin components before enabling anything. AppDev loads project/local settings and its session settings, not user-only plugins. Install only in a disposable authorized target, using the supported Claude Code plugin installation UI or CLI with target-local scope; verify the resulting local settings. Preserve existing settings and do not install automatically. A Python language server such as the official `pyright-lsp` plugin plus its required binary is the first low-risk candidate; use the corresponding language server for another language. Confirm that the plugin actually loads and can report a deliberate type/definition fixture in the selected worktree. Disable it if startup, process count, resource use or context grows unacceptably.

For the review pilot, select one suitable installed `pr-review-toolkit` specialist, e.g. its test-coverage analyst or silent-failure reviewer. The Brain must call the actual discovered subagent type via foreground Agent/Task with `description: review: <specific reason>` and explicit `model: sonnet`, with read-only scope and exact candidate SHA/diff. Check that the selected agent honors test admission and does not edit, publish, spawn further agents or use an unexpected provider. A plugin's default model or fan-out command is not sufficient. Record request/observed model, findings, test evidence, errors and independent review. An unavailable or incompatible specialist is a blocker for that trial, not permission to weaken routing. Keep the existing generic Sonnet review as baseline.

Use the official `claude-code-setup` recommender and skill-creator in separate maintainer sessions when evaluating extensions; do not create an equivalent custom recommender. Do not blindly enable a skill because it appears in the official marketplace. In particular `/simplify` uses parallel review agents and applies edits; `/batch` starts background worktrees and can open PRs; `/ship` publishes and watches PRs. Their defaults are inappropriate for AppDev's current controlled local mode.

## 4. Dynamic workflow migration gate

Native dynamic workflows provide an existing fan-out/retry/resume mechanism and are a useful candidate for a future read-only audit mode. They have a separate concurrency cap, may automatically retry after stalls, and can replay completed work after some failures. The non-interactive usage-limit behavior differs from interactive sessions. A workflow launching agents is not evidence that AppDev observed each `Agent`/`Task` call. Keep native workflows disabled in the default AppDev run; never run `/batch`, `/ship`, agent teams or scheduled publication as a workaround.

Compare one small read-only workflow and the current foreground path on identical disposable fixtures, outside the AppDev default controller. Verify model classification and actual requested/observed routing, effective caps, hook delivery, no nested or unauthorized publication, no unadmitted tests, interrupted/retried writes, pending CI, graceful drain, recovery, exact-head review and accepted merges (if a later publication test is explicitly authorized). Compare usage, elapsed time and verified results. Migration requires equivalent safety and evidence for the entire execution path; do not infer it from feature availability.

## 5. Acceptance checklist and rollback

- [ ] Record real CLI version, plugin versions, effective permissions, scoped credentials, provider and usage settings.
- [ ] Metrics-only receiver: confirm no unapproved destination or content, valid model counts, separate concurrent runs and no-collector behavior.
- [ ] Native sandbox: verify actual Linux enforcement, fail-closed behavior and valid AppDev worktree/hook/test/drain/recovery paths.
- [ ] One language server and one independent reviewer: compare a matched task against baseline, preserving exact SHA and model admission.
- [ ] Dynamic workflow comparison: verify full contract or leave disabled.
- [ ] Run `bash scripts/check-release.sh --offline`, `bash tests/test_release_check.sh` and current CI. Report local and live tests separately.

Roll back an optional experiment by disabling only the tested extension/export configuration using its native mechanism and restoring the prior operator-approved settings. Do not restart an active AppDev run to pick up a new runtime; drain and verify first. No additional inference, credentials, collector deployment or target policy changes are required by the default AppDev path.

## Upstream references

- [Claude Code monitoring](https://code.claude.com/docs/en/monitoring-usage)
- [Claude Code sandbox](https://code.claude.com/docs/en/sandboxing)
- [Claude Code commands](https://code.claude.com/docs/en/commands) and [dynamic workflows](https://code.claude.com/docs/en/workflows)
- [Claude Code code intelligence](https://code.claude.com/docs/en/plugins/code-intelligence) and [plugin overview](https://code.claude.com/docs/en/plugins/overview)
- [Official PR Review Toolkit](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/pr-review-toolkit), [setup recommender](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/claude-code-setup), [security guidance](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/security-guidance)
- [Official skill creator](https://github.com/anthropics/skills/tree/main/skills/skill-creator)

## 6. Native-first target architecture and adoption plan

Status: proposed target design and acceptance plan, 2026-12-04. The detailed architecture proposal is recorded in [issue #6](https://github.com/MSKazemi/appdev/issues/6#issuecomment-7393267049). Prepared against main `06b934079af448b641814ea896faa26fd14f1d4b` (v0.5.1-alpha baseline). Current executable master prompt, launcher and target policies remain authoritative; this document does not enable any plugin or claim live acceptance. Preserve existing queue, scratch, advisory test evidence, recovery and dashboard. Add no new runtime mechanism until a real pilot establishes a concrete need.
### 6.1. Architecture and responsibilities

```mermaid
flowchart TD
  H[Human operator] --> CLI[AppDev CLI / existing optional queue]
  CLI --> B[Sonnet Brain / native goal]
  B <--> GH[GitHub backlog, PRs and existing CI]
  B --> D[Foreground development workers]
  B --> R[Independent review and QA on demand]
  B --> A[Optional upstream architecture specialist]
  D --> W[Isolated task worktrees]
  R --> W
  A --> W
  W --> T[AppDev test admission and native test tools]
  T --> G{Evidence and publication gates}
  G -->|Local| L[Prepared commits and branches]
  L -->|Separate authorized ship run| G
  G -->|Publish authorized| P[GitHub PR and exact-head CI]
  P --> M[Policy-compliant merge and main verification]
  CLI --> S[Private pinned runtime / logs / checkpoint / advisory evidence]
  S --> V[Existing status, agents, retro and dashboard]
  B -. native metrics opt-in .-> O[Existing private OTLP receiver]
  H --> V
```

| Plane | Native/upstream owner | AppDev-specific value |
| --- | --- | --- |
| Work control | GitHub Issues/Projects, dependencies, PRs, Actions | Reconcile eligible work and completion; no second backlog database. |
| Execution | Claude Code CLI, /goal, foreground Agent/Task, Bash, Git worktrees | One Sonnet Brain per Git common directory; model/role admission, bounded slots, backpressure, drain/recovery. |
| Intelligence | Native Claude Code tools and target-local LSP | Select relevant language server and validate diagnostics; no new indexer. |
| Verification | Existing compiler, linter, tests, CI and upstream review agents | Shared test lock, independent exact-head review and policy gates. Existing advisory evidence never silently skips required tests. |
| Security | Scoped credentials, native permissions and sandbox, isolated VM, GitHub protection | Enforce AppDev-specific guard and lifecycle. Hooks and local mode are not a complete isolation boundary. |
| Operations | Native streamed events and OTel; optional existing systemd user unit | Existing pinned runtime, private state, scratch, evidence, status, agents, report, retro, dashboard and bounded queue. No new service. |

Deployment: one trusted non-root Linux workstation or VM with approved subscription login, scoped GitHub access, target toolchains, and existing CI. Two or three developer slots initially; one on-demand reviewer plus one QA task as capacity permits. Use Haiku for routine work, Sonnet for complex/review/escalation, optional existing critical Opus route only when explicitly authorized. Count accepted work and actual pressure, not apparent process count. Run one target at a time on constrained hosts. Independent clones/hosts do not share the Git-common-dir lock. Existing reboot-safe queue repeats the same bounded unattended run; do not build a distributed scheduler or new persistence layer. Systemd unit is operator-enabled only.

### 6.2. Lifecycle contract

1. Supervised onboarding: inspect CLAUDE.md/AGENTS.md, architecture, toolchains, exact tests, approvals, current main and scoped credentials. Review upstream plugin source/version/license/hooks; use native target-local installation, not user-only scope or a custom plugin manager. Record actual loaded names and effective settings. No plugin install/update mid-run.
2. Preflight: appdev check; reconcile pending PRs, worktrees, previous checkpoints, dependencies and main. One Brain assigns independent tasks to verified worktrees. Use existing issue scope and time limit flags when useful.
3. Implement: deterministic Git/build/format/lint first, LSP for navigation, Haiku for reversible work, Sonnet for risk; bounded escalation, not indefinite retry. Tests use existing appdev test admission, including --tail when useful.
4. Verify: T0 reproducer, T1 component/build/lint and targeted regression, T2 exact-head PR CI, T3 current integration candidate, T4 main verification, T5 release checks. One independent general reviewer by default, optional targeted extra only for a demonstrated concern. Fix blocking findings, new head, repeat affected tests and review. AI review is not human approval.
5. Complete: local prepares scoped tested commits and records blocked items, without GitHub writes; authorized publish or separate appdev ship performs policy-compliant PR, exact-head CI, required approvals, merge and main verification. Only Brain publishes. No second publisher.
6. Drain: stop new claims and new agent calls, finish/checkpoint already admitted work, record pending remote checks and exact evidence, preserve worktrees. Recover only after confirming previous writers are gone and reconciling state. Use existing scratch/evidence/queue; never auto-resume ambiguous writes.

Minimal work packet: issue, actual base SHA, verified task worktree, paths/outcome, explicit out-of-scope, route/model, observable acceptance criteria, exact admitted test commands, review choice/reason, publication mode and blockers. Reviewer gets candidate head + base/diff, relevant contracts and test evidence. Require file/line, severity, confidence, reproducible scenario and suggested fix; ensure the reviewer read the correct worktree and did not change it. Missing/denied/ambiguous evidence is unknown, not pass. Use existing prompt/private report; no new task schema service.

### 6.3. Official plugin decisions (all 12)

| Plugin | Use | Integration constraint |
| --- | --- | --- |
| pr-review-toolkit | First adoption candidate; native namespaced foreground specialist using current --review-specialist flag | Target-local installed plugin, explicit Sonnet review: route, exact SHA, no fan-out. After live comparison, promote proven general agent to replace (not duplicate) general review; add one focused specialist only when needed. |
| claude-code-setup | Supervised onboarding and occasional read-only automation audit | Recommend the top few improvements; owner approves any install, hook or MCP change; never run per issue or create a custom recommender. |
| security-guidance | Optional security feedback after compatibility test | Upstream edit warnings, turn-end LLM diff review (Opus by default), SDK commit review require provider/usage, privacy, hooks and drain tests. Keep default off; reuse existing CI scanners and targeted Sonnet security review first. |
| feature-dev | Complex feature exploration/architecture; reuse code-explorer and code-architect directly | Explorer routine/Haiku or complex/Sonnet; architecture Sonnet. Full interactive workflow asks for approval and fans out reviews, so run separately under supervision, not nested inside AppDev. Brain remains sole scheduler. |
| code-simplifier | Bounded refactor when working code has demonstrated complexity | Pick toolkit or standalone, not both. Writer task (not review); current pilot excludes it; new head, retest, independent re-review. |
| code-review | Alternative or supervised PR review | Overlaps toolkit and built-in /code-review, may post PR comments; no mandatory second review path or local publication. |
| commit-commands | Optional interactive commit/PR convenience | Existing Git/gh and appdev ship are sufficient; do not add another publisher or stage unrelated files. |
| hookify | Maintainer drafts small project-specific warnings from recurring retro findings | Human review/tests; never generate enforcement automatically from untrusted text; retain native guard/sandbox. |
| pyright-lsp | Python symbol navigation, type/import diagnostics | Install pyright-langserver, then target-local plugin; verify Python environment and diagnostics, preserve tests/linters. |
| gopls-lsp | Go symbols and interfaces | Install gopls with supported Go toolchain; verify module/worktree resolution; retain go test/static checks. |
| rust-analyzer-lsp | Rust types/traits and navigation | Install rust-analyzer for supported toolchain; measure indexing RAM, retain cargo test/clippy. |
| typescript-lsp | JS/TS definitions and diagnostics | Install typescript-language-server and matching TypeScript; retain tsc/lint/tests. |

Operator example (disposable authorized target):
```bash
claude --version
claude plugin list
claude plugin install pr-review-toolkit@claude-plugins-official --scope local
claude plugin install pyright-lsp@claude-plugins-official --scope local
appdev check
appdev start 1 --review-specialist=code-reviewer
```
Install relevant language server binaries separately. Use the actual registered official marketplace and inspect enabled/loaded plugin, version, agent identities, permissions and resource use. AppDev excludes user-only settings by design. Plugin subagents ignore some frontmatter (permissionMode/hooks/mcpServers); prompt instructions do not enforce a read-only filesystem. Hooks/LSP may run outside the Bash sandbox. Separate maintainer sessions for setup, doctor and any full interactive feature-dev workflow; never launch another CLI inside a guarded run.

### 6.4. Six review specialists without six permanent agents

| Agent | Trigger / output |
| --- | --- |
| code-reviewer | Candidate default one independent general review after acceptance; correctness, conventions, architecture risk. Fall back to adequate independent general review when unavailable; do not claim official agent ran. |
| silent-failure-hunter | Retry, timeout, exception, queue, API/cancellation/fallback changes; swallowed errors, misleading success, failure paths. |
| pr-test-analyzer | Changed behavior, regressions or contracts; missing behavioral tests. Worker implements tests through existing admission. |
| type-design-analyzer | Schemas, interfaces, state machine, types, serialization; invalid states, compatibility/invariants. |
| comment-analyzer | Changed contracts, architecture/API docs and factual status claims; accuracy against source/evidence. |
| code-simplifier | Demonstrated complexity after passing baseline tests; writer-only, exact scoped change and renewed tests/review. Excluded by current review-only pilot. |

Illustrative native Agent input, not a standalone CLI API:
```json
{"subagent_type":"pr-review-toolkit:pr-test-analyzer","description":"review: assess regression coverage of issue 42","model":"sonnet","prompt":"Inspect only the specified candidate worktree and exact base/head diff, acceptance criteria and test results. Report missing behavioral tests with severity and file/line. Do not edit, publish, spawn or run unadmitted tests."}
```
Current pilot requests one selected specialist for first suitable prepared candidate; a request is not guaranteed invocation. Guard requires local mode, exact selected namespaced role, review: and Sonnet, foreground and no new dispatch on drain. Promotion: select proven general reviewer instead of duplicate generic reviewer, add one focused review only if justified. Keep independent broad review if the specialist cannot cover it. Do not lift local-only restrictions before real publication acceptance. Block if mandatory review is unavailable. Use existing model/agent evidence; validate actual role/model and candidate.

### 6.5. All ten native capabilities

| Capability | Recommended use and fit |
| --- | --- |
| /simplify | Supervised scoped cleanup after working baseline, alternative to one code-simplifier task; bundled command fans out and edits. Retest/re-review. |
| /code-review | Independent local correctness review (alternative to toolkit general reviewer). Avoid --fix, --comment and ultra in local-only review. Probe version/plan/headless behavior; ultra cloud review has different usage/authority. |
| /security-review | Dedicated security-relevant changes (auth, input, credentials, networking, data access). Native diff targets origin default branch; reconcile exact base/head and scope. No automatic fixes/writes or substitution for SAST/test/required review. |
| /verify | Build/run and observe behavior where safe, using reviewed per-project run skill if needed (native /run-skill-generator can draft it). Start supervised, no unadmitted tests, external services, production data or background daemons. For library/CLI tasks use deterministic tests. |
| /batch | Separate supervised one-off migration across many independent files; native background workers/PR behavior conflict with AppDev foreground and local policy. Do not layer schedulers. |
| /doctor | Operator diagnosis before new target or CLI update; may offer fixes. Keep existing appdev check for target identity, auth and locks. |
| /skill-doctor | Periodic skill context/usage audit; depends on version/feature availability. Disable low-value skills, do not build skill monitoring. |
| Dynamic workflows | Candidate read-only audits or controlled migrations; retain explicit disable by default. Separate test of route/hook/cap/retry/recovery/drain/publication; replace an existing path only with equivalent evidence and measured benefit. |
| Native sandbox | Current --native-sandbox native Bash restrictions, keep VM isolation, permissions and scoped credentials. Live fail-closed, negative and positive checks. |
| OpenTelemetry | Current --native-metrics native metrics-only OTLP to trusted loopback receiver; no custom exporter or mandatory stack. Keep existing dashboard for lifecycle/verified outcomes. |

Native command names are not automatically shell commands or supported subagent calls. Verify installed version, plan, interactive/headless availability, dispatch and permission behavior for each chosen command. Where UI/approval is required keep supervised. Native /ship differs from appdev ship: keep existing controlled path unless equivalent migration is demonstrated.

### 6.6. Security, observability and simplicity

Native sandbox: isolated Linux VM, non-root, approved scoped credentials; install bubblewrap/socat via approved OS packaging, inspect /sandbox. Actual model Bash must fail on an out-of-scope write and denied host, missing dependencies must fail closed; intended Git/worktree/test/scratch/drain/checkpoint should work. Do not globally disable AppArmor or expose Docker socket, allow broad network or exclude commands just to pass. Prefer existing authorized isolated CI for Docker/cluster integration. Native file/web tools, command hooks, LSP and other helper processes can run outside Bash boundary; keep process/VM isolation. No guarantee of full containment.

Metrics: native --native-metrics requests HTTP/protobuf OTLP to 127.0.0.1:4318, no logs/traces/content, limited identity labels. It does not provision receiver. Verify effective managed destination/proxy, collected fields, absent collector behavior and privacy. Reuse an existing private collector if available; no need for Prometheus/Grafana just to run AppDev. Record input/output/cacheRead/cacheCreation tokens by model, active time and estimated cost; native skill/plugin/agent dimensions only when actually received. Correlate to run/session IDs when reliably exposed. Dashboard/private progress and GitHub remain authoritative for task outcomes, accepted reviews and merges. Missing data unknown; cost estimates not bills, quota or guaranteed savings.

Compare matched baseline tasks at fixed base commits and identical mandatory checks, one extension at a time: verified prepared/merged work, defect/rework, token counts, elapsed time, retries/denials, resource peaks and confirmed findings. Prefer at least five comparable tasks per candidate when practical; small sample exploratory. Keep only if it reduces effort/time for equivalent accepted work or catches material defects baseline missed without harming safety/resource use. No guaranteed savings.

### 6.7. Daily deployment modes and phased acceptance

| Mode | Existing command |
| --- | --- |
| Daily local | appdev start 2 (one relevant validated target LSP) |
| Review pilot | appdev start 1 --review-specialist=code-reviewer |
| Sandbox pilot | appdev start 1 --native-sandbox |
| Metrics pilot | appdev start 1 --native-metrics (trusted receiver required) |
| Complex planning | Separate supervised native Claude setup/feature-dev/doctor session |
| Prepared publication | appdev ship --branches=<approved-branches> under existing gates |
| Overnight | Existing bounded appdev queue / unattended local run only after acceptance |

P1-A baseline: record AppDev/Claude versions, actual installed plugins/effective settings, ordinary matched tasks and current green main. P1-B validate existing local-only pilots separately: real specialist role/model and exact diff; real sandbox negative/positive checks; actual private metrics receipt; one relevant LSP deliberate diagnostic and fix. Prove no unauthorized writes, provider changes, failed drain, or invalidated checks. P2-A promote only accepted general review and target-local LSP; use setup/doctor supervised, sandbox and telemetry remain approved opt-in; publish acceptance separate. P2-B targeted feature explorer/architect, one writer simplifier, security-review and verify where warranted. P3 evaluate /batch, dynamic workflows, native /ship, security-guidance and extra hooks only when measured pain remains; replace, not add parallel orchestration.

Owner/Claude Code work packet: inspect current master prompt and existing tests; start P1-B on a disposable target with scoped credentials, preserve defaults, record actual versions and evidence privately, post sanitized results to #6. Only implement smallest compatibility fix proven necessary, with tests. No automatic plugin installs, model/provider/overage changes, weakening guard, approval rules, CI, or publication. Run offline release checks and current CI for code changes. Keep this issue open pending live acceptance. No LangGraph/CrewAI/Agent SDK wrapper, Redis/Valkey, RabbitMQ, Kubernetes, permanent agents, custom language indexer, security scanner, token-pricing service, plugin registry, second dashboard or second scheduler merely because possible. Prefer native settings and existing CLI over new policy DSL/config parser. Current architecture remains authoritative until approved implementation.

Sources: [Official plugin catalog](https://github.com/anthropics/claude-plugins-official/tree/main/plugins), [review toolkit](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/pr-review-toolkit), [setup](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/claude-code-setup), [feature-dev](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/feature-dev), [security guidance](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/security-guidance), [commit commands](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/commit-commands), [hookify](https://github.com/anthropics/claude-plugins-official/tree/main/plugins/hookify); [plugin scopes](https://code.claude.com/docs/en/plugins/install), [LSP](https://code.claude.com/docs/en/plugins/code-intelligence), [subagents](https://code.claude.com/docs/en/sub-agents), [commands](https://code.claude.com/docs/en/commands), [dynamic workflows](https://code.claude.com/docs/en/workflows), [sandbox](https://code.claude.com/docs/en/sandboxing), [monitoring](https://code.claude.com/docs/en/monitoring-usage).

## 7. First implementation milestone: live native capability acceptance

Use one trusted disposable application target with a small eligible issue, scoped credentials, a reviewed test command and no active AppDev controller. AppDev refuses its own checkout as an application target. The owner chooses and authorizes the target, installs dependencies and plugins only after review, and runs these steps on an actual Claude Code workstation or VM. Do not copy private logs, credentials, repository contents or session IDs into the public issue. All currently implemented pilots are local-only; never add --publish.

### 7.1 Establish the baseline

```bash
# From the authorized disposable application checkout, with a clean baseline.
appdev version
claude --version
claude plugin list
appdev check
git rev-parse HEAD
git status --short
# N is the number of the agreed eligible issue; replace before running.
appdev start 1 --issues=N
```

In a second terminal in the same checkout, observe `appdev status`, `appdev agents`, `appdev logs` and `appdev branches`. Confirm actual routing, prepared candidate head and required test evidence. On a completed run inspect the private final report and `appdev evidence`; the latter is advisory and never replaces required tests. A verified checkpoint is lifecycle evidence, not proof of quality or remote merge. Record the baseline base/head, tested commands, outcomes, elapsed time, confirmed review findings and available model-usage metrics. To exercise shutdown, request `appdev stop` while a separate admitted task is active and verify the actual outcome. Do not repeat work on the original issue if it is already prepared; use an equivalent disposable fixture or comparable independent issue on the recorded base for comparison.

### 7.2 Specialist review and language intelligence

Install the official toolkit in the disposable target using the native installer (confirm the marketplace, installed plugin version, loaded agent identity and effective project/local permissions). Do not enable all marketplace plugins.

```bash
claude plugin install pr-review-toolkit@claude-plugins-official --scope local
claude plugin list
appdev check
appdev start 1 --issues=N --review-specialist=code-reviewer
```

Acceptance: actual foreground invocation of `pr-review-toolkit:code-reviewer`, requested and observed Sonnet, review: route and exact candidate diff/head; review findings tied to source and behavioral evidence; independent general review retained until equivalence is demonstrated; no unauthorized edits, writes, nested/background dispatch, unadmitted tests, provider changes or publication. Confirm drain prohibits further dispatch. A missing plugin, denied/absent invocation or unknown observed model is blocked/unverified, not success. Do not automatically retry with more powerful models. Compare with the baseline; no duplicate permanent reviewer.

Then separately install one appropriate language-server binary using the target's supported toolchain and its official target-local plugin. For Python, for example:

```bash
command -v pyright-langserver
claude plugin install pyright-lsp@claude-plugins-official --scope local
appdev check
appdev start 1 --issues=N
```

Use a harmless type/definition fixture in the disposable target: observe an actual diagnostic and correct navigation to the intended worktree, fix the fixture, run its normal type/lint/test gates, and record resource use. If the language server cannot resolve imports/worktrees or consumes unreasonable resources, disable the pilot locally. Do not add a custom LSP layer.

### 7.3 Sandbox

Run separately from the review and metrics pilots. Verify Ubuntu sandbox dependencies and effective policies under supervision. Missing bwrap/socat must cause the current native-sandbox preflight to refuse admission. Native sandbox requests are not a complete isolation perimeter.

```bash
command -v bwrap
command -v socat
appdev check
appdev start 1 --issues=N --native-sandbox
```

Use a dedicated disposable environment and a harmless operator-created test fixture. Through Claude's actual Bash tool (not an operator shell), verify that a write to an operator-designated path outside the allowed writable roots and a request to an operator-designated disallowed test host are refused, without an unsandboxed retry. Verify legitimate scoped worktree and scratch writes, Git/read/test operations, hook firing and checkpoint/drain/recovery. Inspect permissions for native file tools, LSP and hooks separately; do not make real credential files or production endpoints test targets. Record expected vs observed outcomes. Do not broaden network, filesystem or tool permissions merely to pass.

### 7.4 Metrics

Run separately with a trusted private OpenTelemetry receiver already configured on loopback. Review actual effective settings, managed destination, proxy and identity labels before launch. The launcher does not start the receiver.

```bash
appdev check
appdev start 1 --issues=N --native-metrics
```

Verify actual received session/model token metrics (input/output/cache where present), estimated model cost and active time where supported; record exporter destination, timestamp and aggregate counts. Inspect fields privately for unintended content, repository/account identity and external destinations. Confirm logs/traces and content export are disabled as intended, check two separate runs for attribution, and test absent-receiver behavior on a disposable target. No new API credentials or paid-provider path. Unknown fields/receipt are unknown, not zero. Use the existing dashboard for lifecycle evidence; do not create a second dashboard or collector.

### 7.5 Evidence and promotion gate

| Acceptance item | Required proof | Status (2026-12-04, see section 8) |
| --- | --- | --- |
| Baseline and target | AppDev/Claude versions, actual scoped configuration, base/head and required checks | Pass |
| Reviewer | Actual namespaced role, requested/observed Sonnet, exact head, independent findings and unchanged publication/drain policy | Pass (one task; equivalence with general review not yet shown) |
| Relevant LSP | Loaded server/plugin, correct worktree diagnostic and fix, resource use | Partial: loads and reports diagnostics; wrong root in task worktrees |
| Sandbox | Real positive/negative Bash tests, dependency failure, no unsandboxed retry, legitimate checkpoint/drain | Pass after two fixes (placeholders, keyring token) |
| Metrics | Actual local receipt, privacy inspection, attribution/absence behavior | Pass; identity attributes cannot be disabled |
| Recovery | Real drain/checkpoint and reconciliation, no unadmitted writer or false success | Pass after one fix (worker ack) |

Record each experiment's status as pass/fail/blocked/unknown, versions, exact commit and issue, measured outcomes, checks, confirmed findings, limitations and rollback steps. Use sanitized evidence in #6, not raw events. Only after a separate accepted live trial should a specialist be promoted from selected local pilot to the normal review slot or a publish-capable path. Keep the existing default, guard, routing, exact-head CI and human approval requirements until demonstrated compatible. Reuse the current flags, native settings and CLI; implement a small compatibility fix only if a real observation warrants it. For changes to AppDev itself, run `bash scripts/check-release.sh --offline`, `bash tests/test_release_check.sh` and required GitHub checks; do not treat these fake-CLI tests as live plugin execution.

## 8. Live acceptance results (2026-12-04)

Environment: Linux workstation, Claude Code 2.1.336 (Max subscription, first-party), gh 2.106.0, bubblewrap and socat from the OS packages, AppDev main `83e3623` plus the fixes listed below. Target: the private disposable repository `appdev-pilot` (Python calculator, `python3 -m unittest`), one clone per experiment so that every run starts from the same base `cb475fe` with its own Git common directory. All runs were local mode (no pushes, PRs or GitHub writes), `appdev start 1 --issues=1` unless stated. Each clone had a scoped `.claude/settings.local.json`: the run's `.git/appdev/*` rule, Git, `python3 -m unittest`, read-only `gh` commands, and Read/Edit for the acceptance directory; no `Bash(*)`. Costs below are Claude Code's list-price estimates, not subscription charges.

| Run | Outcome | Wall time | Est. cost | Dispatches (role, model) |
| --- | --- | --- | --- | --- |
| Baseline | CHECKPOINT_RECORDED | 117 s | $0.32 | `routine:` haiku developer; `review:` sonnet general review |
| `--review-specialist=code-reviewer` | CHECKPOINT_RECORDED | 149 s | $0.51 | as baseline, plus `pr-review-toolkit:code-reviewer` (sonnet) |
| pyright-lsp in local scope | CHECKPOINT_RECORDED | 117 s | $0.33 | as baseline |
| `--native-sandbox` (before fixes) | RECOVERY_REQUIRED, issue blocked | 55 s | $0.24 | none: `gh` unauthenticated |
| `--native-sandbox --recover` (fixes, `GH_TOKEN`) | CHECKPOINT_RECORDED | 148 s | $0.42 | as baseline |
| `--native-sandbox`, issue 2, with the scratch fix | CHECKPOINT_RECORDED | 201 s | $0.59 | `complex:` sonnet developer; `review:` sonnet security review |
| `--native-metrics` | CHECKPOINT_RECORDED | 141 s | $0.36 | as baseline |
| Drain (issue 2, `appdev stop` 1 s after dispatch) | CHECKPOINT_RECORDED, reason drained | 169 s | $0.44 | `complex:` sonnet developer; required separate review deferred by the drain |
| `--recover` after the drain | CHECKPOINT_RECORDED | 143 s | $0.41 | `review:` sonnet: the deferred separate review only |

**Plugins and isolation.** `claude plugin install NAME@claude-plugins-official --scope local` writes `enabledPlugins` to the target's `.claude/settings.local.json`, and that plugin loads under AppDev's `--setting-sources project,local`: the session init event listed `pr-review-toolkit` 1.0.1 with its six namespaced agents, or `pyright-lsp` 1.0.0 with the `LSP` tool. The baseline clone loaded none of the operator's eight user-scope plugins, confirming that user extensions stay out.

**Specialist reviewer: pass.** The Brain made one foreground call with `subagent_type: pr-review-toolkit:code-reviewer`, `description: review: native specialist pilot on issue #1 commit 4a03023`, `model: sonnet`, after the general Sonnet review. The agent's own frontmatter says `model: opus`; the explicit request won: all 12 of its turns were observed on Sonnet and the run used no Opus. Its prompt named the exact worktree, head and base; it ran `git diff BASE HEAD`, read the two changed files, ran the tests through the admitted wrapper, left the worktree clean and returned APPROVE with no findings at confidence ≥ 80, stating what it did not check. The general review was kept. One trivial task cannot show the specialist is equivalent to, or better than, the general review; that comparison needs real defects.

**Language server: partial.** pyright-langserver loaded (about 266 MB peak for the whole session) and Claude Code delivered its diagnostics after edits: a deliberate `return "not an int"` in a function annotated `-> int` was reported as `reportReturnType`, and hover worked. The developer never called the LSP tool on this tiny task. The defect: the language server is rooted at the session directory, the shared checkout, while task worktrees live in `.claude/worktrees/agent-*`. From a worktree file, `from calc import subtract` resolved to the main checkout's `calc.py`, which lacks the new function: go-to-definition found nothing and pyright reported `"subtract" is unknown import symbol` for code that is correct in the worktree. AppDev now tells every subagent that the server is rooted at the shared checkout and to check the path and confirm with Read and tests before acting on an LSP result. Do not make an LSP plugin a default until diagnostics follow the worktree.

**Sandbox: pass after two fixes.** Through Claude's own Bash tool with AppDev's exact sandbox settings: a write outside the checkout failed (`Read-only file system`) and a write inside succeeded; `example.com` was refused by the sandbox proxy (`deny network-outbound`) while `api.github.com` answered 200; the same write retried with `dangerouslyDisableSandbox: true` still failed, so `allowUnsandboxedCommands: false` holds without AppDev's guard. With bwrap and socat removed from `PATH`, Claude Code refused to start (`sandbox required but unavailable`, exit 1). Two incompatibilities surfaced in the first AppDev run and are fixed:
- `gh` kept its token in the desktop keyring, which sandboxed commands cannot reach (the D-Bus socket is blocked), so inside the run `gh` was unauthenticated and the Brain recorded the issue as blocked with "bad credentials". The preflight passed because it runs outside the sandbox. `start --native-sandbox` now refuses a keyring-only token and asks for a scoped `GH_TOKEN`; with `GH_TOKEN` exported, `gh api` works inside the sandbox. Never open the keyring socket to the sandbox.
- Inside the sandbox, protected dotfiles that do not exist (`.bashrc`, `.gitconfig`, `.mcp.json`, `.vscode`, `.claude/settings.json`, `.claude/agents`, ...) appear as `/dev/null` character devices. The Brain's `appdev checkpoint` ran in the sandbox and recorded them as untracked files; the launcher's inventory outside the sandbox did not see them, so the run ended `RECOVERY_REQUIRED`, and test evidence never counted a tree as clean. Inventory and evidence now ignore untracked character devices, which Git cannot track.

Linked worktrees under `.claude/worktrees`, `.git/appdev` run state and Git metadata are inside the checkout and writable. The per-run scratch directory under `/tmp` is not, and sandboxed Bash got `Read-only file system` there although the prompt tells workers to put probe scripts in it. Sandbox runs now add exactly that directory as `sandbox.filesystem.allowWrite`; a probe confirmed the scratch directory became writable while a sibling directory under `/tmp` stayed read-only. Hooks, the LSP server and Claude's own file tools run outside the Bash sandbox.

After these fixes, with a scoped `GH_TOKEN` exported, the sandbox run (`--recover` after the blocked one) read the issue, dispatched the developer and reviewer, recorded a checkpoint whose worktree inventory contained no placeholders, recorded clean test evidence on the new head, and ended `CHECKPOINT_RECORDED`.

**Metrics: pass, with identity attributes.** A loopback-only OTLP/HTTP receiver got 15 `application/x-protobuf` posts, all to `/v1/metrics`; nothing to logs or traces. Metrics: `session.count`, `token.usage`, `cost.usage`, `active_time.total`, `lines_of_code.count`, `code_edit_tool.decision`, delta temporality, one session id. Token totals per model and type matched the run's own result event exactly (Sonnet: 38 input, 12,914 output, 556,534 cache read, 45,341 cache creation). Resource attributes: service name and version, OS type and version, host architecture; no host name or repository. **Every data point carries `user.email`, `user.id` and `organization.id`**, and Claude Code 2.1.336 has no switch to drop them (`OTEL_METRICS_INCLUDE_*` covers account UUID, entrypoint, repository, resource attributes, session id and version only). Keep the receiver private, or strip these attributes in the collector before forwarding. Prompts, tool input and repository names were not present. With no receiver listening, a session with the same settings finished normally (exit 0, no delay).

**Drain and recovery: pass after one fix.** `appdev stop` one second after a developer was dispatched: the developer finished its task, no further agent was dispatched (the target's required separate review was deferred and reported as pending), the Brain acknowledged, recorded `checkpoint drained` naming the branch, head and tests, and the run ended `CHECKPOINT_RECORDED`. The developer subagent had also run `appdev ack` itself. Claude Code names subagents in hook events (`agent_id`, `agent_type`; absent for the Brain), so the guard now refuses `ack`, `checkpoint`, `stop` and `drain` from subagents, in any segment, including through the test wrapper, `bash`/`timeout`/`env` prefixes and `$APPDEV_LAUNCHER`. A new start after the unverified sandbox run was refused (`prior run was not verified ... use start --recover`), as designed. `start --recover` on the drained issue read the previous summary, reused the prepared branch, ran only the deferred separate review and the tests, and finished.

**Commit identity.** The workstation had no Git identity. Workers then chose an author themselves: `Claude <noreply@anthropic.com>` in some runs, the repository owner's name and address copied from the history in others. The preflight now warns when the checkout has no `user.email`; set the identity the target expects before starting.

### Not covered

- Publication mode with any pilot: the pilots stay local-only.
- A specialist finding a real defect, other specialists, and comparison against the general review over several tasks.
- Concurrency above one development slot; repository-labelled metrics; two concurrent metrics runs.
- Other language servers, and an LSP that follows the worktree.
- Managed settings or a corporate proxy overriding the sandbox or metrics destination (none was present).
- `claude-code-setup`, `security-guidance`, `feature-dev`, dynamic workflows and the native slash commands: unchanged from the decisions in sections 6.3 and 6.5. Dynamic workflows were compared later; see section 9.

## 9. Workflow comparison, versions and usage (2026-12-05)

### 9.1 Native dynamic workflow against AppDev's foreground path

Claude Code 2.1.337, the same private disposable target, base `b0f0015`, the same two issues (`subtract`, and a security-relevant safe `divide`), local only. Acceptance checks outside both clones were written before the workflow arm ran and before the AppDev results were read. The workflow arm was a plain `claude -p` session on Sonnet with project/local settings, a `Workflow` allow rule, a blocked push URL and an observation-only hook. The arms ran one after the other and did not have identical permissions.

| | AppDev `start 2 --issues=1,2` | Native workflow |
| --- | --- | --- |
| Hidden checks | both pass | both pass |
| Wall time | 293 s | 143 s |
| List-price estimate | $0.91 | $0.61 |
| Models | Haiku and Sonnet developers, Sonnet reviewers | Sonnet only, as asked in the prompt |
| Agents | 4 foreground | 4 workflow agents |
| Branches | second stacked on the first | independent; they conflict with each other |
| Reviewer's own probe script | security reviewer ran one, in the run's scratch directory | not run: that arm's permission settings did not allow it, so the review was partly by reading |
| End state | verified checkpoint | report text only |

**What AppDev's controls could see.** The `PreToolUse` hook received the one `Workflow` call and the workflow agents' own tool calls (with `agent_id` and type `workflow-subagent`). It received no `Agent` or `Task` call for any of the four agents; only `SubagentStart` and `SubagentStop` reported them. AppDev's model and route-prefix admission and its refusal to dispatch after a drain request act on `Agent`/`Task` in `PreToolUse`, so none of them would apply inside a workflow. Command guards on Bash would still see the agents' commands.

**Decision: keep dynamic workflows disabled in AppDev runs.** The faster, cheaper result is one sample of two tiny tasks and does not outweigh losing dispatch admission. Reconsider if a hook can inspect and refuse each workflow agent before it starts. Not tested: stopping a workflow mid-run, a usage limit inside a workflow, publication, and larger tasks.

### 9.2 Completion rule, observed

Two AppDev local runs of the same two issues in one clone. The first ended on its first complete report (293 s, 25 turns, four agents) with no further rounds. The second counted the verified earlier record: it started no agent, reran the tests and finished in 47 s of session time (12 turns, $0.20).

### 9.3 Versions and usage impact

AppDev needs Claude Code 2.1.261 or later, and 2.1.285 for `--native-sandbox`. Plugin versions and licences were read from the local copy of the official marketplace (`0222014`); AppDev redistributes none of them. "Not measured" means no usage claim is made.

| Plugin | Version | Licence | Components | Measured usage impact |
| --- | --- | --- | --- | --- |
| pr-review-toolkit | 1.0.1 | Apache-2.0 | agents, commands | One specialist added over three tasks: about 15% more time and 21% higher estimate, no better result |
| claude-code-setup | 1.0.0 | Apache-2.0 | skills | Not measured |
| security-guidance | 2.0.23 | Apache-2.0 | hooks | Not measured; adds model calls of its own |
| feature-dev | 1.0.1 | Apache-2.0 | agents, commands | Not measured |
| code-simplifier | 1.0.0 | Apache-2.0 | agents | Not measured |
| code-review | 1.0.1 | Apache-2.0 | commands | Not measured |
| commit-commands | 1.0.1 | Apache-2.0 | commands | Not measured |
| hookify | 0.1.1 | Apache-2.0 | agents, commands, skills, hooks | Not measured |
| pyright-lsp | 1.0.0 | Apache-2.0 | language server | About 266 MB peak for the session; one tiny task, no time difference seen |
| gopls-lsp, rust-analyzer-lsp, typescript-lsp | 1.0.0 | Apache-2.0 | language server | Not measured |

| Native capability | Seen in an AppDev run on 2.1.336 | Minimum version stated in the official docs (read 2026-12-05) | Measured usage impact |
| --- | --- | --- | --- |
| `/simplify`, `/code-review`, `/security-review`, `/verify`, `/doctor` | listed | none stated for the base command; some options have their own | Not measured |
| `/batch` | listed | 2.1.281 only for use outside a Git repository | Not measured |
| `/skill-doctor` | listed | 2.1.252 (from a page summary) | Not measured |
| Dynamic workflows | disabled by AppDev | none stated for the feature; some options have their own | Section 9.1 |
| Native sandbox | opt-in | none stated; AppDev requires 2.1.285 | No matched comparison |
| OpenTelemetry metrics | opt-in | none stated for the base feature; some variables have their own | No difference attributable on one task |

Sources: [commands](https://code.claude.com/docs/en/commands), [workflows](https://code.claude.com/docs/en/workflows), [sandboxing](https://code.claude.com/docs/en/sandboxing), [monitoring](https://code.claude.com/docs/en/monitoring-usage).
