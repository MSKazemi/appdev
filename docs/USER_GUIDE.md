# AppDev user guide

Detailed operating instructions. Start with the [README](../README.md).

- [Quick start on an existing Linux development VM](#quick-start-on-an-existing-linux-development-vm)
- [Scoped runs and bigger models](#scoped-runs-and-bigger-models)
- [Reviewing prepared work and past runs](#reviewing-prepared-work-and-past-runs)
- [When a run is done](#when-a-run-is-done)
- [Shared test lock](#shared-test-lock)
- [Ship prepared work and clean up branches](#ship-prepared-work-and-clean-up-branches)
- [Queue runs overnight](#queue-runs-overnight)
- [Scratch directory and test evidence](#scratch-directory-and-test-evidence)
- [Dashboard](#dashboard)
- [Unattended and time-limited runs](#unattended-and-time-limited-runs)
- [Monitor activity](#monitor-activity)
- [Monitor completed GitHub issues](#monitor-completed-github-issues)
- [Agent activity and occupancy](#agent-activity-and-occupancy)
- [Haiku-first model routing](#haiku-first-model-routing)
- [Recover interrupted work](#recover-interrupted-work)
- [Session isolation](#session-isolation)
- [Commit attribution](#commit-attribution)
- [Reuse native Claude Code capabilities](#reuse-native-claude-code-capabilities)
- [GitHub integration](#github-integration)
- [First live pilot checklist](#first-live-pilot-checklist)

## Quick start on an existing Linux development VM

From the intended application checkout (not the AppDev checkout), verify CLI version, authentication, remote and working state:
```bash
cd ~/projects/my-app
claude --version
claude auth status --text
gh auth status
git remote -v
git status --short
```

Prerequisites: Bash, modern Git (absolute git-common-dir support), util-linux flock, Python 3 (standard library only), gh, current Claude Code (conservative minimum 2.1.261) with native /goal in print mode, trusted application checkout, approved first-party subscription authentication and target-specific scoped permissions. Only standard GitHub.com HTTPS/SSH origins with a single matching fetch/push repository and default main are supported by this launcher. Configure the normal Claude Code permission allow/deny rules once for legitimate repository operations, tests, reading the drain marker and CI/PR management, in the target's `.claude/settings.json` (shared) or `.claude/settings.local.json` (personal). The session does not load user-level settings, so rules saved only at user scope do not apply (see [Session isolation](#session-isolation)). The launcher uses dontAsk, which denies unapproved calls rather than requesting routine interaction; it never uses bypassPermissions. Required GitHub approvals and unavailable permissions can still block a task. Inspect effective settings, provider and billing before starting. The preflight refuses any AppDev checkout as a target: by canonical name, by the presence of the AppDev prompt and guard files (forks and renames), and by sharing the installation's Git common directory. It also rejects common paid-provider environment overrides and checks the reported first-party subscription login, but is not a comprehensive provider/billing audit. Inspect effective settings and disable paid overage.

The run's own commands (`test`, `checkpoint`, `ack`) live in a per-run copy of the launcher, so the target needs an allow rule for that directory, with the absolute path of its Git directory; `appdev check` prints it:

```json
{"permissions": {"allow": ["Bash(/home/you/my-app/.git/appdev/*)"]}}
```

The form ending in `/:*` does not match. This rule also admits `appdev test -- COMMAND` for any command the guard does not refuse. Sessions skip your user settings; AI attribution in commits and pull requests is off unless the target's settings ask for it (see [Commit attribution](#commit-attribution)).

Run the read-only preflight from the application checkout (start repeats it):
```bash
appdev check
```
Expect `PREFLIGHT_OK` for the intended repository. This checks local prerequisites, reported authentication, remote identity, default branch and write role; it does not verify actual subscription billing, token write scopes, Projects V2 permissions, branch rules or CI. If needed, log in with `claude auth login` and `gh auth login`; the owner can grant the required GitHub project scope via `gh auth refresh -s project` when authorized. Configure and verify scoped Claude permissions once in a trusted interactive session (`/permissions`), saved to the project or local scope of the target.

**First run:** use a disposable authorized target with real GitHub CI, project, two independent issues and a dependency. Start with two slots and test graceful drain before unattended real-repository use. Follow the [first live pilot checklist](#first-live-pilot-checklist).

Optionally use tmux to keep the foreground session alive across SSH disconnects:
```bash
tmux new -s app-dev
```

Start a local-first development pilot with two development slots:
```bash
appdev start 2
```

**Publication is opt-in.** The default prepares changes locally and reads GitHub, without publishing PRs or changing the board. Only use `appdev start 3 --publish` for an application whose existing policies and permissions actually permit automated publication; it never waives human review, CI or branch protections. Keep a target local until its maintainer review requirements are satisfied. Foreground-only operation may reduce parallelism; measure actual concurrency rather than claiming the configured slot count is active.

From another terminal in the same application checkout or one of its linked worktrees:
```bash
appdev status
appdev stop
```

`appdev status` begins with **What is going on**: whether the run is running, done, blocked or needs you; why; the agents still working; work on this computer that is not yet in `origin/main`, on every local branch with or without a worktree folder, saying whether it was pushed; the final report; and the commands to run next. Branches whose changes already reached `main`, also by squash or rebase, are only counted. `appdev status --github` adds each branch's pull request. The comparison uses what was last fetched. Every run ends by printing the same summary. The sections under *Details* keep the underlying evidence.

The examples use the installed `appdev` command. From an AppDev development checkout, use the path of its `bin/appdev` instead.

## Scoped runs and bigger models

```bash
appdev start 2 --issues=12,15          # work only these issues
appdev start 2 --issues=12 --allow-opus  # also permit rare Opus escalation
```

Scoped runs suit a large backlog where most items need people, hardware or approval. Routing stays Haiku first, then Sonnet. `--allow-opus` additionally admits `critical:` dispatches with `model: opus` for that run only; it uses more of your subscription quota. Scope is an instruction to the Brain, not a guard-enforced restriction.

## Reviewing prepared work and past runs

```bash
appdev branches [--github]   # local branches not yet in origin/main
appdev retro [--runs N]      # friction in the latest runs (default 10)
```

Both are read-only. `branches` compares with `origin/main` as last fetched, trial-merges without writing to the repository and shows what the latest checkpoint claimed. `retro` counts refusals, permission denials, timeouts, lock waits and unreturned agent calls, and replays refused shell commands through the current guard. It prints no prompts, commands or file contents; keep its output private.

## When a run is done

An item the previous verified run of the same publication mode recorded as delivered or blocked counts as evidence while its issue is unchanged (never for `ship`), and the report says which items rest on that. After the first complete final report the run only runs or fixes required gates on the final head; it starts no new backlog branches. The cost: a wrong earlier record survives until its issue changes.

A run that ends on an API error stays `RECOVERY_REQUIRED`. `status` says whether the error looks transient, that the last checkpoint is stale, and how to recover. When the Claude usage limit stops a run, the outcome says so and gives Claude's reset message; recover after the limit resets.

## Shared test lock

`appdev test --tail N -- COMMAND` prints only the last N lines (1-999), saves the whole output privately beside the run and exits with the command status.

Admitted tests share one lock per repository. Running a full suite by hand through `appdev test` while a run is active makes the run's tests wait, and after 480 seconds fail with exit 75. That message and `appdev status` name the holding process, how long it has held the lock, its worktree and its command.

A `start --recover` run also gets `previous-summary.md`: the earlier outcome, checkpoint note, worker reports, worktrees changed since (since the run started if it recorded no checkpoint) and, for locked worktrees, whether the locking process still runs. `clean` reports the same and never unlocks. It is private and unverified.

## Ship prepared work and clean up branches

```bash
appdev ship 2                            # commit finished work, push, open pull requests, merge
appdev ship --branches=fix/a,feat/b      # only these local branches
appdev ship --clean                      # then remove redundant local branches
appdev ship --clean=remote               # ...and those on origin
appdev clean                             # preview local cleanup; changes nothing
appdev clean --yes --remote              # delete local and origin branches
```

`ship` is a publish run that claims no new issues: it takes work earlier runs left on local branches, brings it up to date, tests and reviews it, opens pull requests and waits for checks. It merges only where the target repository's own policy allows; otherwise the pull request stays open and the report names the approval needed.

`clean` deletes a branch only on evidence that its changes reached the default branch: it is merged, it was squash- or rebase-merged, or a merged pull request had exactly that head. In doubt it stays. It also keeps `main`, `master`, `develop`, `gh-pages`, `release/*`, patterns added with `git config --add appdev.keep 'PATTERN'`, branches used by an open pull request, a rebase or a bisect, and checked-out branches. `--remote` also deletes branches on `origin`, whoever pushed them, so preview first; it leaves `origin` alone for forks or when open pull requests cannot be listed. `--worktrees` also removes worktrees of such branches, including their ignored files, but not worktrees that are locked, changed, mid-operation, hiding files from status or without a commit of their own.

Every deleted tip is kept under `refs/appdev/deleted/` and logged in `.git/appdev/deleted-branches.log`; restore one with `git branch NAME COMMIT`. To discard these saved tips, delete the refs with `git update-ref -d`.

`--clean` (with `ship` or `start --publish`) cleans local branches after a verified run that finished, not one that was stopped, timed out or blocked. It removes worktrees only under `.claude/worktrees/` and, with `--branches`, touches only those names. `--clean=remote` includes `origin`.

## Queue runs overnight

```bash
appdev queue add --until 07:00 --recover-after-reboot 2   # start options, or: ship ...
appdev queue run        # in this terminal, or from the systemd user unit
appdev queue status
appdev queue unit       # prints a unit and how to enable it; installs nothing
appdev stop             # drains the active run and ends the queue
appdev queue cancel
```

The queue repeats one unattended run, each limited to the whole hours left, and never changes publication mode or scope. It ends at the end time (it needs at least one hour left to start a run), on `appdev stop`, on a blocked or very short run, and on any unverified run. If it was interrupted during a run it started, it waits for you, unless `--recover-after-reboot` was given, the machine really rebooted, no lock is held and no process works in the repository's worktrees; then it recovers once. A shell left open in the checkout therefore prevents recovery.

## Scratch directory and test evidence

Each run gets a mode-0700 directory under `$TMPDIR` (default `/tmp`) that the session may Read, Write and Edit; nothing else becomes writable. It is removed after a verified run unless it holds a Git repository or worktree, and otherwise kept until you or the system clears it. Checked live with Claude Code 2.1.336: writes inside succeeded for the main session and a worker, writes outside were refused.

`appdev test` records each command's result; `appdev evidence` lists the latest result of each command on the current commit when the tree was and is clean, the record is under 24 hours old and the worktree, host, tool, environment variables and lockfiles match. It is advisory: it never skips a test. Ignored files (other than the command itself), installed packages, services and time can differ without being detected. Because environment variables count, records made inside a run usually do not match from your own shell.

## Dashboard

```bash
appdev --repo ../my-app dashboard                    # write the page once
appdev --repo ../my-app dashboard --watch --github   # keep it current until the run ends
```

The command writes one self-contained page to the target's `.git/appdev/dashboard.html` (readable only by you) and prints its `file://` address. It starts no server, runs no script in the page and changes nothing; to stop a run, use `appdev stop`. The page has four views:

- **Overview:** run state, mode, running time, time limit, active agents, slots and usage estimate (API-equivalent, not a subscription charge); *Needs you* (run problems, branches that conflict with `origin/main`, local heads that differ from their pull request, failing checks, pull requests ready for review, branches that add nothing); agents now; the test-lock holder; run facts; today's counts; recent task activity and the final report.
- **Work board:** issues showing a sign of work by stage (in progress, queued in this run, prepared locally, pull request open, done today), plus the run's scoped issues, ongoing issues, issues opened and closed today and all open issues.
- **Branches & PRs:** local branches not in `origin/main` with ahead and behind counts, a trial merge that writes nothing, worktree changes, pull request, checks and the latest checkpoint claim; open pull requests, today's pushes, merges and commits. `integration/` branches are listed but never reported as needing you.
- **Runs:** recent runs with outcome, reason, duration, cost estimate, workers and a link to each final report, plus friction counts from finished runs (the same logs as `appdev retro`).

Every status says where it comes from: **Observed** (seen live in this run), **Claimed** (said by a report or checkpoint) or **Verified** (confirmed by git or GitHub). `--github` adds read-only `gh` queries at most once a minute, including checks and review state for the 20 newest open pull requests; without it, or when a query fails, those show as unknown, never as zero. The same data is written to `dashboard.json` beside the page for other tools. "Today" means the local date. Both files can contain task descriptions and report text, so treat them as private. They are an overview of observations, not verification.

## Unattended and time-limited runs

```bash
appdev start 2 --unattended --hours=8            # prepare work locally overnight
appdev start 2 --unattended --hours=8 --publish  # may also open and merge, within target policy
```

`--unattended` tells the Brain that nobody will answer: it records anything needing a person as blocked and moves to the next eligible item, and checks that `main` passes the required local gates before building on it. Without `--hours` it stops after 8 hours. `--hours=N` (1–24) works with or without it: when the time passes, the session guard creates the same drain marker as `appdev stop`. The guard acts on the next tool event, so admitted work and a long command can run past the limit. Where `systemd-inhibit` permits, an unattended run asks the system not to sleep; still check power and lid settings.

It grants no extra authority. Merging without human review happens only if the target repository's own written policy allows it; otherwise the run leaves prepared branches for you. Instructions are not enforcement, so protect `main` with required checks before leaving a publish run alone. AppDev does not restart a run that ends early, for example on a subscription usage limit or a failure.

## Monitor activity

The default terminal display is now a concise timestamped activity feed. From another terminal in the same application checkout:

```bash
appdev status
appdev status --github
appdev logs
appdev logs --follow
# Sensitive raw diagnostic output, only when needed:
appdev logs --raw
```

Use `appdev logs --lines 100 --follow` to view the last 100 activity lines and follow the selected run (default 40; range 0–10000). Following stops by itself, with a one-line note on stderr, once that run is finalized, superseded or its launcher is gone; Ctrl+C stops only the viewer. The Brain's final report is saved in full as `final-report.md` in the private run directory (path shown by `appdev status`); the activity log shows it once instead of repeating a truncated copy. If a short follow-up comes after the full report, the longer earlier report is kept at the end of that file. Live and historical readable output uses color and aligned level/component labels on a suitable terminal; redirected output keeps the existing plain format. Set `APPDEV_COLOR=never` or `APPDEV_COLOR=always` before start, or use `logs --color auto|always|never`. `NO_COLOR` and `TERM=dumb` disable coloring even when forced. On a light terminal background set `APPDEV_THEME=light` (default `dark`) for darker teal, orange, green and grey; labels such as `WARN` and `ERROR` always carry the meaning, so color is never the only signal. Raw viewing is byte-preserving for the selected lines and never colored. Existing activity logs remain readable.

Worker context uses short hashes of observed parent call identifiers; dispatch call identifiers correlate with worker output when the provider supplies them. Task identifiers use a separate namespace and are not assumed to be the same as call identifiers. Model names are marked requested or observed; elapsed values are based on locally received task start/end events, not provider execution timing. Repeated identical active progress is suppressed only in the readable log; raw events and snapshot counters are retained. Color indicates observed event type, not verified tests or merges. Readable logs sanitize control characters, not secrets. Status groups launcher, guard/recovery, observed workers and local tests while preserving the first lifecycle line.

From any directory, including the AppDev installation checkout, you may explicitly select a local application checkout for monitoring:

```bash
appdev --repo ../my-app agents --watch
appdev --repo /path/to/my-app status
appdev --repo /path/to/my-app logs --follow
appdev --repo /path/to/my-app issues --watch
```

The `--repo PATH` selector must precede the command and is supported only by `status`, `agents` (including `agent`), `logs` and `issues`. It never starts or stops a controller, scans unrelated repositories, or selects a target automatically. Run viewers use the selected checkout's Git common directory, including linked worktrees. The issue viewer reads the selected checkout's GitHub origin and does not require a recorded run. Agent and status views identify the selected checkout; a missing run message includes the target and selection hint, while invalid run metadata is reported separately. An empty target viewed with `agents` or `logs` does not initialize run metadata. Raw log stdout remains byte-preserving. Other commands must still be run from the intended application checkout.

Status shows the lock, configured slots, observed model and task events, recent activity and local worktrees. It distinguishes requested models from observed child models. Reported task states are not proof of worker health, acceptance or merges. Some CLI versions or mechanisms may omit task/model events. An old run started before this upgrade has no new telemetry: status still works, including the optional repository-wide GitHub snapshot, and logs reports their absence. Do not start a second controller or restart an active run solely to get the new display.

The optional GitHub snapshot uses bounded, read-only CLI queries for up to 20 open PRs and 10 latest workflow runs; it is repository-wide, not attributable to this agent run, and is not a quality gate. Default status makes no network or model calls. The log viewer releases control locks before following output; Ctrl+C in the separate viewer stops only that viewer. It follows the selected run, not future runs.

## Monitor completed GitHub issues

From the target application's checkout (or with the explicit `--repo PATH` selector):

```bash
appdev issues
appdev issues --today
appdev issues --watch
appdev issues --today --watch
```

This read-only operator view fetches up to 1000 open and 1000 closed issues via authenticated `gh issue list`, using the checkout's standard GitHub.com origin. It reports open issues, closures with reason `COMPLETED`, not-planned/duplicate closures, unknown closure reasons, and today's completed closures in the machine's local timezone. The detail list shows up to ten most recent completed closures in the fetched sample; `--today` restricts that detail list to today's closures. Counts are repository-wide, not attributed to an AppDev run, and may be incomplete when either query reaches its limit. Separate open/closed queries are not an atomic GitHub snapshot. `--watch` (alias `--follow`) refreshes every 60 seconds after a successful snapshot until Ctrl+C; a failed/invalid snapshot exits with an error instead of showing invented zero counts. No local run, Claude call, control lock, GitHub mutation, or metadata creation is required.

A closed-as-completed issue is **not independently verified solved**. Local-only development may leave fixes in worktrees without closing issues; other contributors may close issues. Check `appdev status --github`, `gh pr list --state merged --base main`, linked issue/PR evidence and required post-merge checks before claiming engineering completion. See the [completion gates](DEVELOPMENT_AND_MERGE_WORKFLOW.md).

## Agent activity and occupancy

From a target application checkout (no additional model or network calls):

```bash
appdev agents
appdev agents --watch
# --follow is an alias for --watch; refreshes every two seconds.
APPDEV_COLOR=never appdev agents
```

The viewer separates the Brain, observed Agent/Task invocations, and unlinked native agent tasks. It shows reported/observed model versus requested model, dispatch description, last tool/phase and receipt age. Configured slots are not a pool of running agents. `ACTIVE` means recent execution/response evidence; `WAITING` means an outstanding tool result (the tool may be executing), a reported task wait or API backoff; `STARTING` is a request/queued observation. `IDLE` requires an explicit idle report, not silence. `UNKNOWN` includes nonterminal observations older than 120 seconds or from an ended run. Tool returns and terminal task events are reported evidence, not acceptance or merge verification. Counts are observed invocation states, not actual process counts; unlinked tasks are not additive. The unobserved configured cap remainder is not verified idle capacity.

New runs request optional Claude session-state events and maintain a separate observation registry in the existing private progress snapshot. No new hooks, permissions, processes, model calls or scheduling decisions are introduced. A task is joined to a call only by explicit identifiers; unavailable events on older CLI versions/older runs produce partial observations. Legacy progress snapshots expose reported agent tasks without inventing model or call identities. Waiting for the test lock or remote CI cannot yet be reliably attributed to a particular worker unless the relevant event explicitly reports it. The watcher follows one selected run, samples locks briefly, and exits when the run finishes or is superseded; Ctrl+C only stops the viewer. Run `appdev status` for the controller outcome. See the [Claude Code stream event reference](https://code.claude.com/docs/en/agent-sdk/typescript) for version-dependent fields.

## Haiku-first model routing

New runs require explicit native Agent/Task model requests, not just a default. The Brain classifies work and supplies a short description such as:

| Declared description | Required model |
| --- | --- |
| `routine: fix documentation typo` | `haiku` |
| `review: inspect parser diff` | `sonnet` |
| `complex: concurrency race` | `sonnet` |
| `escalation: failed targeted fix` | `sonnet` |

The session guard rejects missing or inconsistent class/alias requests without auto-approving anything. Haiku remains the non-forced default; explicit per-call selection wins over an agent definition and default in supported Claude Code versions. The guard checks the declared route, not actual task complexity or effective provider selection. Managed settings, allowed-model policy, installed extensions and alias resolution can still affect which model runs; do not change managed settings or force Haiku onto reviews.

`appdev agents` reports requested and observed model-family counts and MATCH/MISMATCH/UNKNOWN for observed invocations. A single invocation may use several families; counts are not token usage or subscription savings. New monitor sessions emit one ROUTING WARN per detected mismatch and retain observed families even if the worker later uses the requested model. Unknown or legacy evidence is not verification. If a mismatch appears, stop new affected dispatches and inspect effective settings/model access rather than assuming Haiku worked. See [model routing](COST_AWARE_MODEL_ROUTING.md) for a controlled acceptance procedure. Existing runs retain their original admission policy; restart only after the active run is safely finalized.

## Recover interrupted work

From the target checkout:

```bash
appdev status
appdev recover
# After confirming old writers are gone and inspecting the inventory:
appdev start 2 --recover
```

The `recover` command is read-only and lists worktree HEADs, branches, locks and dirty paths, then names the folders to look at and the commands to run next. Starting after an unverified run requires the explicit `--recover` flag. The new run records all existing worktrees and references the previous run. Brain must reconcile that work before claiming replacements. The launcher does not commit, stash, reset, prune or back up file contents automatically; preserve the actual worktrees and inspect orphaned writers first. Do not run another controller against the same target from another clone/host. The local lock covers only one Git common directory and its linked worktrees. It cannot provide distributed exclusion or detect every orphan after forced termination.

If an earlier `appdev` shell function or alias exists, remove it so that the installed command is used.

## Session isolation

The Brain session loads only the target's project and local settings (`--setting-sources project,local`), this run's session settings, and no MCP servers (`--strict-mcp-config`). Your user-level `~/.claude/settings.json`, `~/.claude/CLAUDE.md`, user plugins, user hooks and MCP servers are not loaded, so the run behaves the same whichever operator starts it and does not carry unrelated tools into the context. Measured with Claude Code 2.1.332 on one workstation: 153 tools, 16 MCP servers and 20 plugins without isolation; 25 tools, no MCP servers and only managed plugins with it. A live probe confirmed that the session's `--settings` hooks still fire in the Brain and inside subagents under isolation.

What this means for operators:
- Put rules the Brain must follow in the target's `CLAUDE.md`, and permission rules in its project or local settings.
- To give a target extra tools, enable an installed plugin in the target's project settings (`"enabledPlugins": {"<plugin>@<marketplace>": true}`); that still loads under isolation (verified on 2.1.332). Plugins enabled only in user settings do not. A language-server plugin matching the target's language is a useful, low-cost choice. Avoid plugins whose skills start their own subagents: the routing guard denies Agent calls without a `routine:`/`review:`/`complex:`/`escalation:` description and explicit model. Managed (organization) plugins and policies always apply.
- Git-level hooks, such as commit identity or attribution checks in your Git configuration, still run on every commit because they belong to Git, not Claude Code.
- An instruction in your user-level `CLAUDE.md` does not reach the session, including one about commit attribution (see below).
- Reasoning effort is set explicitly: `APPDEV_EFFORT=low|medium|high|xhigh|max` (default `high`) before `appdev start`.

## Commit attribution

AI attribution is off by default. Runs turn off Claude Code's own commit co-author trailer and pull request footer, and the guard refuses commit and pull request commands containing an AI co-author or "generated with" line, as well as pushes of unpublished commits that carry one (for example work prepared by an earlier run). To have attribution, ask for it in the target's `.claude/settings.json` or `settings.local.json` with a non-empty `attribution` text or `"includeCoAuthoredBy": true`. Human co-authors are not affected.

The guard reads commands, so this is a safety net: a message taken from a file (`git commit -F FILE`, `gh pr create --body-file`) is not read at that step, such a commit is caught only at push when the guard can tell what is pushed, and other tools' wording may not be recognized. Use a Git hook where it must never happen.

## Reuse native Claude Code capabilities

Local-only experimental pilot options use native Claude configuration and installed plugins, not a new execution framework:

```bash
# Run from a disposable authorized target, after reviewing the plugin.
claude plugin install pr-review-toolkit@claude-plugins-official --scope local
appdev start 1 --review-specialist=code-reviewer
# Separate experiments; review prerequisites and effective managed settings first.
GH_TOKEN=... appdev start 1 --native-sandbox  # a scoped token: the sandbox cannot reach the keyring
appdev start 1 --native-metrics  # requires a trusted local OTLP receiver
```

The options request a selected official foreground Sonnet reviewer, the native Bash sandbox, or metrics-only native OpenTelemetry to loopback. They do not install extensions, provision a collector or change target settings. They are rejected with `--publish`. All three passed a first live acceptance with Claude Code 2.1.336 on a disposable target; the [results](NATIVE_CLAUDE_CODE_REUSE.md#8-live-acceptance-results-2026-12-04) list what was proven, the fixes it led to, and the limits: metrics always carry the account's email and organization id, and a language server resolves imports against the shared checkout rather than the task worktree. Keep required independent review and existing gates; use the native plugin CLI for language servers. See the compatibility guide linked below for limitations.


Prefer native telemetry, language-server plugins, bundled skills and sandboxing over custom equivalents. See the [native capability reuse and compatibility guide](NATIVE_CLAUDE_CODE_REUSE.md) for opt-in recipes, version constraints and acceptance gates. Dynamic workflows remain disabled inside AppDev because their separate scheduler, retry behavior and publication paths are not yet covered by the current foreground contract; the existing `Workflow` tool denial remains in place. Do not enable all official plugins by default.

## GitHub integration

GitHub is the source of truth for existing Projects V2, epics, child issues, dependencies, milestones, PRs and CI. The Brain uses authenticated gh/API calls and discovers real board fields, permissions and branch policies before making changes. No separate GitHub service is required. See the [integration contract and live acceptance checklist](DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract). Publish runs, including `ship`, have opened and merged pull requests after CI checks on real GitHub ([issue #1](https://github.com/MSKazemi/appdev/issues/1), [issue #32](https://github.com/MSKazemi/appdev/issues/32)). Projects write access has not been validated. The launcher delegates GitHub operations to Claude; it is not an independent enforcement engine.

## First live pilot checklist

Run only on an explicitly authorized disposable GitHub repository with main, a real CI workflow, no production deployment or paid side effects, two small independent issues and a dependent third issue. Configure least-privilege Claude tool permissions and subscription/auth settings; never weaken target approval rules. Do not reuse a dirty or active real application as the test target.

1. Update AppDev to the intended main commit; record the commit, target SHA, installed CLI version and preflight result. Run offline verification first.
2. In the disposable target, invoke `appdev check`, then `appdev start 2` (default local mode). In another terminal inspect `appdev status` and the private readable log. Observe the actual SessionStart hook, requested and reported models, and overlapping worker activity rather than counting worktrees. Record the initial issue/PR and main state.
3. Exercise two targeted test requests via the shared wrapper. Confirm serialization and release after a failed command. Confirm that no unapproved push, PR or board mutation occurs. A local-only pilot does not establish real write-mode behavior.
4. While work is active, issue `appdev stop`. Verify acknowledgement, no new dispatch/claims, completion or a safe checkpoint of already admitted work, and preservation of dirty changes. Compare worktree refs and contents as appropriate; status metadata alone is not a backup.
5. Where a real CI run is already pending on the authorized disposable target, verify that drain records it as pending instead of waiting indefinitely. Use read-only GitHub status. Never fabricate a green check or bypass human review.
6. Verify final exit and outcome. `CHECKPOINT_RECORDED` is local evidence only; `RECOVERY_REQUIRED` is a valid conservative result for an interrupted or unverified run. If needed, inspect `appdev recover`, confirm previous writers have stopped, and only then run `appdev start 2 --recover`. Verify reconciliation without duplicate claims or discarded changes. A second stop must also finish or report recovery required truthfully.
7. Record only redacted summaries, exact commits, observed events, before/after worktree evidence, test commands, pending CI state, actual blockers and final outcome in [issue #1](https://github.com/MSKazemi/appdev/issues/1). Keep raw transcripts private. Issue #1 holds the completed first pilot; record repeat pilots and regressions in a new issue.

The release checker and fake-CLI suites do not replace this pilot.
