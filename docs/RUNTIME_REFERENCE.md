# AppDev runtime reference

How a run is launched, guarded, recorded and verified. For daily use see the [user guide](USER_GUIDE.md).

## What happens

The Brain audits the existing backlog and PRs, sets dependency-aware work packets, assigns isolated implementation tasks, dispatches independent work as capacity becomes free, and integrates only eligible reviewed/tested PRs. Local tests are targeted at development checkpoints; expensive suites run on existing CI. Full regressions run when required, risk warrants, or at appropriate scheduled/release gates. See the [enterprise testing policy](ENTERPRISE_STAGED_TESTING.md).

## What stops a local run from publishing

The session guard reads shell commands and refuses recognized pushes and GitHub writes. It can be wrong, so local runs also change git's environment for the session: every push over SSH is refused whatever the URL looks like, and `pushInsteadOf` rules make pushes over HTTPS or the git protocol fail.

This is a safety net with known gaps, not a hard limit:

- A command that deliberately removes those environment variables is not stopped.
- An HTTPS or git-protocol remote with an explicit `pushurl`, or covered by a longer `pushInsteadOf` rule of your own, can still be pushed to. AppDev warns at start about what it detects; remotes added during a run are not checked.
- Tests that redirect an HTTPS URL to a local repository with `insteadOf` may find their pushes blocked.
- `gh` and API writes are limited only by the guard and by your credential. `APPDEV_LOCAL_GH_TOKEN` gives a local run a read-only token you created as `GH_TOKEN`, but a command that unsets it can still use any login `gh` has stored.

A real limit needs an account or session that holds no write credential. Publish runs are not changed.

## How a run is launched

The launcher runs Claude in print mode with /goal and streaming JSON output. The `/goal` text holds only the completion condition for the run's publication mode (Claude Code limits it to 4000 characters); run-specific details such as the launcher and drain-marker paths are appended to the master prompt as a "This run" section in the private `brain-prompt.md`. Output is rendered by a standard-library monitor into readable activity; raw events are retained privately (see [Runtime upgrades](#runtime-upgrades)). It explicitly disables experimental teams, forks, nested agents, advisor, dynamic workflows and native background tasks/agent view via environment flags and session settings, sets Haiku as the non-forced default subagent model, and sets the native Agent-tool cap to developer slots + 2. The cap is not a universal process limit. Verify effective settings, real model selection and actual limits. Use scoped CLI tools and native foreground subagents, not a permanent team for every role. Actual foreground parallelism depends on Claude Code. Three slots is a proposed starting limit; reduce it on constrained hosts and increase only after measurement (the launcher accepts 1-6). Full experimental team mode is an optional separate workflow, not required by this launcher.

## Runtime upgrades

New runs capture the launcher, guard, monitor, agent registry, routing module and master prompt into a private, per-run `runtime/` directory before launching Claude. The runtime manifest records protocol 1, an exact SHA-256 content identity, per-file hashes, and installation HEAD when available (working bytes may differ from that commit). The guard hook, worker helper path, monitor, and finalizer all use that snapshot; the files are read-only to reduce accidental edits. This is version isolation, not a sandbox or tamper-resistant storage. External status/stop still address the target Git common directory. A missing, changed, or incompatible snapshot prevents a verified checkpoint; the stop marker remains available for a known protocol even if runtime files are missing. Unknown protocol metadata requires manual recovery. Legacy runs created before snapshots still reference shared files.

Do not update the installation during startup. After a new snapshot-backed run is initialized, a compatible installation update affects only subsequent runs. Review any existing exact-path Claude permission rules for the pinned helper path before starting; do not grant blanket Bash permissions. The launcher never automatically expands those rules. Keep the existing private runtime directory until recovery evidence is no longer needed; it contains the exact prompt and code used. Do not restart an active run solely to upgrade. For a legacy run without a snapshot, wait for safe finalization before pulling new runtime code.

Each newly launched run stores `activity.log` (bounded readable lines), `events.jsonl` (raw stdout event stream) and an atomically replaced `progress.json` in the private per-run Git metadata directory. The snapshot is rewritten at most about once per second, immediately for session-init, task-state and result events, and once more when the stream ends, so finalization always reads the complete last state. Claude stderr remains on the terminal. Logs may contain sensitive data even when the display omits full tool inputs/results; do not commit, upload or share them without review. Retention is manual; raw log files grow with usage. Claude's exit code is recorded separately from monitor failure, and neither proves verified engineering completion. The monitor observes events only and adds no LLM calls or merge authority.

Stop is a graceful drain request: it writes a per-run marker without killing anything. The guard rejects new native Agent/Task dispatches and unbounded CI watches; the Brain acknowledges and checkpoints existing work. Status reports the guard, drain acknowledgment, local test lock, and final outcome. Once Claude and the monitor exit, the launcher closes new drain, acknowledgement and checkpoint admission under the transition lock before calculating its final outcome. `FINALIZING` means the outcome is being recorded; `FINALIZED` with the launcher lock still held means the outcome exists but the lock has not yet been released. A repeated earlier drain remains idempotent; a first late stop is rejected. Inspect surviving processes if the lock does not clear. Pending external CI can be reconciled after restart. A CLI exit code of zero is not success by itself: finalization also requires an observed successful CLI result event. A missing result or a result reporting an error requires recovery. Newly configured runs also require exact matching streamed tool results for observed foreground Agent/Task invocations, including child assistant parent IDs; missing or ambiguous invocation evidence requires recovery even when the task-event list is empty. A returned tool error or denial resolves the invocation only, not the assigned work. This independent evidence check does not prove process health or task acceptance, and older run records retain their original contract. `CHECKPOINT_RECORDED` is local checkpoint evidence, not proof of merges. `RECOVERY_REQUIRED` (launcher exit 3 if CLI and monitor succeeded) means terminal evidence is missing, stale or incomplete. Older runs without outcome metadata are unverified.

## Local test admission and graceful shutdown

Startup now records `STARTING` and performs initial inventory without holding the transition lock. A drain requested before startup admission cancels the launch without running Claude and leaves an unverified startup record for reconciliation. New snapshot-backed checkpoints use a two-phase protocol: record an admission token under the control lock, inspect worktrees outside it, then validate the token, active run and drain state before saving evidence. A subsequent tool call or a newly requested drain invalidates the pending checkpoint; retry with the correct reason. Transition lock waits are bounded (5 seconds for ordinary commands/hooks, 10 seconds for finalization); a contention error is not successful admission. Git inspection itself may still take time, and the launcher does not cancel already-admitted work or guarantee a bound on all external commands.

All admitted local test commands share a Git-common-directory lock. For example, from a Python application's intended worktree:

```bash
appdev test -- uv run pytest tests/test_example.py
```

From elsewhere, enter the worktree in the same command: `cd /path/to/worktree && appdev test -- uv run pytest`. Inside a run, workers use the run's own copy of the launcher by its absolute path. Only this form is accepted: one plain path (no quotes, `$` or other shell syntax) and no further chaining.

The command hook denies recognized direct test invocations (e.g. `pytest`, `uv run pytest`, `python -m pytest`, common package test commands) and points to this wrapper. The wrapper waits up to 480 seconds (`APPDEV_TEST_LOCK_WAIT` changes this) to acquire the lock, exits 75 on acquisition timeout, and otherwise returns the test command's status. It serializes test commands, not subprocesses inside one suite; select test-worker counts appropriate to the host. A test command can still be interrupted by CLI/OS limits. Use targeted tests and existing CI whenever the target permits; never skip mandatory local tests.

`RUNNING` -> `DRAIN_REQUESTED` -> guard observation -> `DRAIN_ACKNOWLEDGED` (Brain calls `ack`) -> complete/checkpoint admitted work -> final checkpoint and Stop hook -> `CHECKPOINT_RECORDED` or `RECOVERY_REQUIRED`. No automatic process killing. The hook rejects ordinary new Agent/Task dispatches after the request, disables selected alternative background paths and requires known CI watches to use a 30/60-second foreground timeout before drain. During drain use CI snapshots and record pending jobs instead of watching. Known CI watches and detached/session-launch commands are denied through the local test wrapper as well; the hook also rejects recognized grouped shell background operators. The hook classifies nested `sh`/`bash`/`dash`/`zsh`/`ksh -c` scripts (including through simple `env`/`timeout`/`nice` prefixes and inside the test wrapper) and executable `$(...)` or backtick substitutions the same way as top-level commands. Single-quoted or escaped backticks are treated as literal text. Commands it cannot classify, such as an unterminated quote, a `-c` without a script, or nesting deeper than four levels, are denied. `before.json`, `checkpoint.json`, `after.json` and `outcome.json` retain worktree metadata and the reported recovery note in the private run directory. Subsequent tool calls invalidate a terminal checkpoint; interrupted task events remain sticky in the monitor.

The launcher uses session-specific `--settings` with command hooks, without modifying target or user settings or auto-approving tools, and isolates the session from user-level settings, plugins and MCP servers (see [Session isolation](USER_GUIDE.md#session-isolation)). Check that status shows `Guard: startup observed` on a new run. These controls are not an OS security sandbox or an exhaustive shell parser. Arbitrary scripts, indirect commands, other sessions, manual terminal activity, unmanaged MCP operations and managed settings may bypass or restrict them. Local mode denies recognized Git/GitHub writes and MCP calls, but it is not credential isolation. `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS` does not cover MCP tasks, which Claude Code can still run in the background. The guard denies MCP tools only in local mode, so in publish mode a background MCP task can outlive a graceful drain. Do not use the launcher as a security boundary or on untrusted repositories. A successful checkpoint compares worktree HEAD/status metadata, not content hashes or copies. An API error, CLI hook continuation limit, crash or VM failure can still interrupt work. Missing final evidence produces an unverified outcome rather than a false graceful success. A live test must validate hook firing, model routing, permissions, foreground concurrency and actual shutdown behavior.

## Validation and status

Run offline wrapper tests and the release-check regression suite without a live Claude subscription or GitHub mutation, from the AppDev checkout:

```bash
bash scripts/check-release.sh --offline
bash tests/test_release_check.sh
```

The same commands run in GitHub Actions, together with ShellCheck (warnings and errors) and Ruff (the correctness rules in `ruff.toml`), each pinned by version and checksum. Main-branch runs also use a full checkout and a checksum-pinned Gitleaks release to execute the existing release checker; secret findings and scan logs are not published as artifacts or printed in public CI. Maintainers preparing a release should also run the opt-in full-history check, `bash scripts/check-release.sh --release` (requires Gitleaks, a clean `main` equal to the fetched `origin/main`, and full history), and review remote refs, issues, author metadata and license rights before publishing. The offline checker is not a live orchestration test.

These checks run fake Claude and GitHub CLIs. They cover argument and preflight guards, admission, locking, drain, checkpoint, monitor and exit semantics, but they do not prove Claude's real scheduling, permissions, model selection, drain compliance, or CI and merge behavior. The CI workflow is the current record of which checks pass; see [CHANGELOG.md](../CHANGELOG.md) for changes. First live pilot: a disposable authorized repository with multiple independent issues, existing CI and a stop request while work and CI are active. Verify that no new issues are claimed, current work is safely finished or checkpointed, and main stays healthy. Measure throughput and resource use before scaling to real applications.

Other documents are optional references; the master prompt, the README and these guides take precedence. More automation is justified only by observed problems.

Official references: [Claude Code /goal](https://code.claude.com/docs/en/goal), [CLI reference](https://code.claude.com/docs/en/cli-reference), [subagents](https://code.claude.com/docs/en/sub-agents), [permission modes](https://code.claude.com/docs/en/permission-modes).

Native controls reference: [Claude Code environment variables](https://code.claude.com/docs/en/env-vars), [subagents](https://code.claude.com/docs/en/sub-agents), [command hooks and Stop evidence](https://code.claude.com/docs/en/hooks), [session settings](https://code.claude.com/docs/en/settings). Previous research/observations are historical; this document and the updated master prompt describe the current runtime.

## Files

| File | Purpose |
| --- | --- |
| [AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) | Canonical enterprise operating instructions |
| [bin/appdev](../bin/appdev) | Check/start/status/logs/stop/recover/test launcher |
| [bin/appdev_guard.py](../bin/appdev_guard.py) | Session hook, test admission and checkpoint outcome controls |
| [bin/appdev_monitor.py](../bin/appdev_monitor.py) | Local event rendering and best-effort progress snapshot |
| [bin/appdev_agents.py](../bin/appdev_agents.py) | Read-only agent observation registry and `appdev agents` viewer |
| [bin/appdev_routing.py](../bin/appdev_routing.py) | Declared model-routing policy and model-family evidence |
| [bin/appdev_clean.py](../bin/appdev_clean.py) | Branch and worktree cleanup |
| [bin/appdev_dashboard.py](../bin/appdev_dashboard.py) | Static dashboard page and its data |
| [bin/appdev_evidence.py](../bin/appdev_evidence.py) | Advisory test evidence by commit |
| [bin/appdev_queue.py](../bin/appdev_queue.py) | Bounded, reboot-safe run queue |
| [bin/appdev_report.py](../bin/appdev_report.py) | `appdev branches` and `appdev retro` reports |
| [install.sh](../install.sh), [scripts/update.sh](../scripts/update.sh) | Per-user installation and updates |
| [scripts/check-release.sh](../scripts/check-release.sh) | Offline regression gate and opt-in release secret scan |
| [User guide](USER_GUIDE.md) | Daily operation |
| [CHANGELOG.md](../CHANGELOG.md) | Notable changes |
| [tests/test_appdev.sh](../tests/test_appdev.sh) | Offline launcher regression tests |
| [tests/test_appdev_guard.py](../tests/test_appdev_guard.py) | Cross-worktree lock and guard regression tests |
| [ENTERPRISE_STAGED_TESTING.md](ENTERPRISE_STAGED_TESTING.md) | Test tiers, CI sharding, risk gates and measurement |
| [Agent team architecture](AGENT_TEAM_ARCHITECTURE.md) | Extended roles and optional team design |
| [Development and merge workflow](DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Issue/PR quality gates and [native GitHub integration contract](DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract) |
| [Cost-aware model routing](COST_AWARE_MODEL_ROUTING.md) | Haiku-first routing and advisor research |
| [AWS setup](AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Optional future recovery infrastructure |
