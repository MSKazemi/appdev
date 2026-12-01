# Reuse native Claude Code capabilities

Status: compatibility review, 2026-11-30. Baseline `b46ad975554171a2e9afe32cb0eb9e410e3f1e0a`, main. Track live acceptance in [issue #6](https://github.com/MSKazemi/appdev/issues/6). The last documented live Claude Code version is 2.1.332; the launcher minimum is 2.1.261. This review did not install or run Claude Code, plugins, a collector or a sandbox. Check the actual installed version, feature availability, plan, effective settings and provider before any trial.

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

The sandbox pilot requires Claude Code 2.1.285+ and Linux `bwrap`/`socat` on PATH. It requests startup failure if sandbox dependencies are unavailable, no unsandboxed retries, no Bash auto-approval, and GitHub-only additional network allowlist (`github.com`, `api.github.com`). It adds no filesystem write paths or socket exceptions. Effective managed settings and existing restrictions can override the requests; external worktrees, Git credentials and dependency downloads may be blocked. Do not loosen a policy to finish a pilot. The metrics pilot requests native metrics-only OTLP HTTP/protobuf at `http://127.0.0.1:4318/v1/metrics`, no logs/traces/content, and no account UUID/repository labels. Supply a trusted local collector before launch and inspect inherited proxy/telemetry variables and effective managed settings; some identity attributes remain and managed settings may override the destination. The launcher does not verify reception or control the collector. No additional API credentials or inference are used by AppDev for these settings.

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
