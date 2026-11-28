# AWS Autonomous Development Pipeline

Enterprise continuous development with a Sonnet Brain, parallel Haiku/Sonnet workers, staged testing, independent review, serialized integration and graceful drain. Keep the infrastructure simple: Claude Code native /goal and subagents, Git/GitHub, existing CI, and one small Linux launcher. The master prompt is the operating specification. No new database or orchestration platform is required.

## Quick start on an existing Linux development VM

Install/update the shared repository once, outside your application:
```bash
mkdir -p ~/projects
git clone https://github.com/MSKazemi/aws-dev-pipeline.git ~/projects/aws-dev-pipeline
# If already cloned, update it:
git -C ~/projects/aws-dev-pipeline pull --ff-only origin main
```

From the intended application checkout (not aws-dev-pipeline), verify CLI version, authentication, remote and working state:
```bash
cd ~/projects/my-app
claude --version
claude auth status --text
gh auth status
git remote -v
git status --short
```

Prerequisites: Bash, modern Git (absolute git-common-dir support), util-linux flock, Python 3 (standard library only), gh, current Claude Code (conservative minimum 2.1.261) with native /goal in print mode, trusted application checkout, approved first-party subscription authentication and target-specific scoped permissions. Only standard GitHub.com HTTPS/SSH origins with a single matching fetch/push repository and default main are supported by this launcher. Configure the normal Claude Code permission allow/deny rules once for legitimate repository operations, tests, reading the drain marker and CI/PR management. The launcher uses dontAsk, which denies unapproved calls rather than requesting routine interaction; it never uses bypassPermissions. Required GitHub approvals and unavailable permissions can still block a task. Inspect effective settings, provider and billing before starting. The preflight rejects common paid-provider environment overrides and checks the reported first-party subscription login, but is not a comprehensive provider/billing audit. Inspect effective settings and disable paid overage.

Run the read-only preflight from the application checkout (start repeats it):
```bash
~/projects/aws-dev-pipeline/bin/appdev check
```
Expect `PREFLIGHT_OK` for the intended repository. This checks local prerequisites, reported authentication, remote identity, default branch and write role; it does not verify actual subscription billing, token write scopes, Projects V2 permissions, branch rules or CI. If needed, log in with `claude auth login` and `gh auth login`; the owner can grant the required GitHub project scope via `gh auth refresh -s project` when authorized. Configure and verify scoped Claude permissions once in a trusted interactive session (`/permissions`).

**First run:** use a disposable authorized target with real GitHub CI, project, two independent issues and a dependency. Start with two slots and test graceful drain before unattended real-repository use. See the [final readiness review and pilot checklist](docs/FINAL_READINESS_REVIEW.md).

Optionally use tmux to keep the foreground session alive across SSH disconnects:
```bash
tmux new -s app-dev
```

Start continuous development with three development slots:
```bash
~/projects/aws-dev-pipeline/bin/appdev start 3
```

From another terminal in the same application checkout or one of its linked worktrees:
```bash
~/projects/aws-dev-pipeline/bin/appdev status
~/projects/aws-dev-pipeline/bin/appdev stop
```

### Monitor activity

The default terminal display is now a concise timestamped activity feed. From another terminal in the same application checkout:

```bash
../aws-dev-pipeline/bin/appdev status
../aws-dev-pipeline/bin/appdev status --github
../aws-dev-pipeline/bin/appdev logs
../aws-dev-pipeline/bin/appdev logs --follow
# Sensitive raw diagnostic output, only when needed:
../aws-dev-pipeline/bin/appdev logs --raw
```

The example relative path assumes sibling checkouts; otherwise use the installed absolute path. Status shows the lock, configured slots, observed model and task events, recent activity and local worktrees. It distinguishes requested models from observed child models. Reported task states are not proof of worker health, acceptance or merges. Some CLI versions or mechanisms may omit task/model events. An old run started before this upgrade has no new telemetry: status still works, including the optional repository-wide GitHub snapshot, and logs reports their absence. Do not start a second controller or restart an active run solely to get the new display.

The optional GitHub snapshot uses bounded, read-only CLI queries for up to 20 open PRs and 10 latest workflow runs; it is repository-wide, not attributable to this agent run, and is not a quality gate. Default status makes no network or model calls. The log viewer releases control locks before following output; Ctrl+C in the separate viewer stops only that viewer. It follows the selected run, not future runs.

Each newly launched run stores `activity.log` (bounded readable lines), `events.jsonl` (raw stdout event stream) and an atomically replaced `progress.json` in the private per-run Git metadata directory. Claude stderr remains on the terminal. Logs may contain sensitive data even when the display omits full tool inputs/results; do not commit, upload or share them without review. Retention is manual; raw log files grow with usage. Claude's exit code is recorded separately from monitor failure, and neither proves verified engineering completion. The monitor observes events only and adds no LLM calls or merge authority.

Stop is a graceful drain request: it writes a per-run marker, does not kill anything, and instructs the Brain to stop claiming new issues while finishing or safely checkpointing already assigned tasks. Follow status and the final transcript. A launcher exit is not proof that all merges passed. Starting again creates a fresh run and reconciles existing work; inspect orphaned workers/PRs before restarting after a crash. Do not run another controller against the same target from another clone/host. The local lock covers only one Git common directory and its linked worktrees. It cannot provide distributed exclusion or detect every orphan after forced termination.

If an earlier appdev shell function was installed, remove it or use the absolute path above. Optional shell alias:
```bash
alias appdev="$HOME/projects/aws-dev-pipeline/bin/appdev"
# Then: appdev start 3; appdev status; appdev stop
```

The launcher runs Claude in print mode with /goal and streaming JSON output, rendered by a standard-library monitor into readable activity; raw events are retained privately as described above. It explicitly disables experimental teams, forks, nested agents and advisor via environment flags, sets Haiku as the non-forced default subagent model, and sets the native Agent-tool cap to developer slots + 2. The cap is not a universal process limit. Verify effective settings, real model selection and actual limits. Use normal scoped CLI tools and native parallel subagents, not a permanent team for every role. Three slots is a proposed starting limit; reduce it on constrained hosts and increase only after measurement (the launcher accepts 1-6). Full experimental team mode is an optional separate workflow, not required by this launcher.

## What happens

The Brain audits the existing backlog and PRs, sets dependency-aware work packets, assigns isolated implementation tasks, dispatches independent work as capacity becomes free, and integrates only eligible reviewed/tested PRs. Local tests are targeted at development checkpoints; expensive suites run on existing CI. Full regressions run when required, risk warrants, or at appropriate scheduled/release gates. See the [enterprise testing policy](docs/ENTERPRISE_STAGED_TESTING.md).

## GitHub integration

GitHub is the source of truth for existing Projects V2, epics, child issues, dependencies, milestones, PRs and CI. The Brain uses authenticated gh/API calls and discovers real board fields, permissions and branch policies before making changes. No separate GitHub service is required. See the [integration contract and live acceptance checklist](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract). Projects write access and real target CI behavior have not yet been validated. The launcher delegates GitHub operations to Claude; it is not an independent enforcement engine.

## Graceful shutdown

RUNNING -> DRAIN_REQUESTED -> finish or checkpoint in-flight work -> verify eligible merges/main -> terminal report -> stop. No new backlog claims during drain. Blockers, unresolved required approvals, pending checks or resource limits are reported rather than forcing unsafe completion. The native goal evaluator and model cooperation are not hard enforcement of drain semantics; the shell marker/locking is deterministic, and the actual agent's adherence still needs real target testing. The session can pause/exit on limits or errors. Neither tmux nor the launcher guarantees unattended restart or exactly-once work across VM failure.

## Files

| File | Purpose |
| --- | --- |
| [AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) | Canonical enterprise operating instructions |
| [bin/appdev](bin/appdev) | Read-only check/start/status/logs/graceful-stop launcher |
| [bin/appdev_monitor.py](bin/appdev_monitor.py) | Local event rendering and best-effort progress snapshot |
| [tests/test_appdev.sh](tests/test_appdev.sh) | Offline launcher smoke tests |
| [FINAL_READINESS_REVIEW.md](docs/FINAL_READINESS_REVIEW.md) | Tested readiness, known limitations and first live pilot |
| [ENTERPRISE_STAGED_TESTING.md](docs/ENTERPRISE_STAGED_TESTING.md) | Test tiers, CI sharding, risk gates and measurement |
| [Agent team architecture](docs/AGENT_TEAM_ARCHITECTURE.md) | Extended roles and optional team design |
| [Development and merge workflow](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Issue/PR quality gates and [native GitHub integration contract](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract) |
| [Cost-aware model routing](docs/COST_AWARE_MODEL_ROUTING.md) | Haiku-first routing and advisor research |
| [AWS setup](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Optional future recovery infrastructure |
| [Claude Code capability audit](docs/CLAUDE_CODE_CAPABILITY_AND_EFFICIENCY_AUDIT.md) | Optional advanced research |

## Validation and status

Run offline wrapper tests without a live Claude subscription or GitHub mutation:
```bash
bash ~/projects/aws-dev-pipeline/tests/test_appdev.sh
```

Final review: ready for a controlled pilot, not production-certified. Bash syntax and expanded offline tests passed for read-only preflight, invalid auth/version/provider/target and argument guards, command/model/cap/goal construction, duplicate launcher exclusion across linked worktrees, cooperative marker creation and idempotent drain, separate run records, exit-code propagation and prompt-repository self-target guard. These tests use a fake CLI; they do not prove Claude's real scheduling, permissions, model selection, compliance with drain or CI/merge behavior. First live pilot: a disposable authorized repository with multiple independent issues, existing CI and a stop request while work/CI is active. Verify that no new issues are claimed, current work is safely finished or checkpointed, and main remains healthy. Measure throughput and resource use. Then use real applications and scale cautiously.

No target application CI, branch protection, VM, credentials or billing settings changed. Prior docs remain optional references; the master prompt and this README take precedence. Keep this shared repository on main. More automation is justified only by observed problems, not as an initial requirement.

Official references: [Claude Code /goal](https://code.claude.com/docs/en/goal), [CLI reference](https://code.claude.com/docs/en/cli-reference), [subagents](https://code.claude.com/docs/en/sub-agents), [permission modes](https://code.claude.com/docs/en/permission-modes).
