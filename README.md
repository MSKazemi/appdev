# AppDev — Autonomous Development Pipeline

**Experimental alpha · Linux · Claude Code · GitHub**

AppDev is a lightweight, local-first autonomous software engineering launcher. It coordinates a Sonnet supervisor and focused Haiku/Sonnet workers using native Claude Code subagents, Git worktrees, an existing GitHub backlog and CI. It runs on a Linux workstation or development VM; AWS is optional. No extra orchestration service, database, or Kubernetes cluster is required.

The goal is more **verified engineering work per unit of model usage**, not simply more agents or autonomous merges. The master prompt is the operating specification. The launcher supplies deterministic local admission and recovery evidence around that workflow.

> **Alpha and trust boundary:** use only on an authorized, trusted, disposable target first. The default local mode does not intentionally publish changes, but is not a security sandbox or credential-isolation mechanism. Do not supply production or administrator credentials, and do not let untrusted issue/PR text override engineering instructions. Live acceptance of multi-agent work, graceful drain and restart was recorded on disposable targets in [issue #1](https://github.com/MSKazemi/appdev/issues/1); recovery after a run killed mid-work was accepted once in local mode ([issue #51](https://github.com/MSKazemi/appdev/issues/51); not with a test running at the moment of the kill, and not a reboot). Real GitHub Projects write access has not been accepted live. See [security guidance](SECURITY.md) and [known limitations](#validation-and-status).

## Why AppDev?

- **Brain-led scheduling:** a supervisor reconciles issues, dependencies and PR state; focused workers implement independent work packets in Git worktrees.
- **Cost-aware routing:** Haiku-first low-risk work, Sonnet for complex work and independent review, with existing subscription limits and escalation policies respected.
- **Staged testing:** targeted local validation, shared test admission across worktrees and existing CI for broader checks where policy permits.
- **Publication controls:** local preparation by default, optional publication only after applicable target approvals and CI.
- **Recoverable operation:** readable activity and status, a cooperative drain request, checkpoints and explicit unverified outcomes rather than treating process exit as success.

## Architecture

```mermaid
flowchart TD
    O[Operator] --> L[appdev launcher]
    L --> B[Sonnet supervisor]
    B --> G[GitHub backlog and CI]
    B --> W1[Focused worker A]
    B --> W2[Focused worker B]
    W1 --> T[Shared local test admission]
    W2 --> T
    T --> R[Independent review and required checks]
    R --> P[Local prepared changes]
    R -. "Only when authorized" .-> M[Policy-compliant PR / integration]
    L --> S[Private activity and recovery evidence]
    O -. "Cooperative stop" .-> L
```

This diagram describes the intended operating workflow; it does not imply hard isolation or guaranteed model concurrency.

## Install and update

Linux, for your user only (no `sudo`). Read the script before running it:

```bash
curl -fsSLo appdev-install.sh https://raw.githubusercontent.com/MSKazemi/appdev/main/install.sh
less appdev-install.sh
bash appdev-install.sh            # follow releases; add --main to follow the main branch
```

It clones AppDev into `~/.local/share/appdev` and links `~/.local/bin/appdev`.

```bash
appdev version                    # what is installed, and where
appdev update --check             # is there a newer version?
appdev update                     # install it
appdev update --main              # switch to unreleased changes (--release switches back)
```

Updates never run by themselves. They refuse to overwrite local changes in the installation, and runs already started keep their own pinned copy; do not update while a run is still starting. To uninstall, remove `~/.local/bin/appdev` and `~/.local/share/appdev`. Run history stays in each application's `.git/appdev/`.

To develop AppDev itself, clone the repository and run `./bin/appdev`; update that checkout with `git pull`.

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

`appdev status` begins with **What is going on**: whether the run is running, done, blocked or needs you; why; the agents still working; work on this computer that is not on `origin/main`; the final report; and the commands to run next. Every run ends by printing the same summary. The sections under *Details* keep the underlying evidence.

The examples use the installed `appdev` command. From an AppDev development checkout, use the path of its `bin/appdev` instead.

### Scoped runs and bigger models

```bash
appdev start 2 --issues=12,15          # work only these issues
appdev start 2 --issues=12 --allow-opus  # also permit rare Opus escalation
```

Scoped runs suit a large backlog where most items need people, hardware or approval. Routing stays Haiku first, then Sonnet. `--allow-opus` additionally admits `critical:` dispatches with `model: opus` for that run only; it uses more of your subscription quota. Scope is an instruction to the Brain, not a guard-enforced restriction.

### Reviewing prepared work and past runs

```bash
appdev branches [--github]   # local branches not yet in origin/main
appdev retro [--runs N]      # friction in the latest runs (default 10)
```

Both are read-only. `branches` compares with `origin/main` as last fetched, trial-merges without writing to the repository and shows what the latest checkpoint claimed. `retro` counts refusals, permission denials, timeouts, lock waits and unreturned agent calls, and replays refused shell commands through the current guard. It prints no prompts, commands or file contents; keep its output private.

### When a run is done

An item the previous verified run of the same publication mode recorded as delivered or blocked counts as evidence while its issue is unchanged (never for `ship`), and the report says which items rest on that. After the first complete final report the run only runs or fixes required gates on the final head; it starts no new backlog branches. The cost: a wrong earlier record survives until its issue changes.

A run that ends on an API error stays `RECOVERY_REQUIRED`. `status` says whether the error looks transient, that the last checkpoint is stale, and how to recover. When the Claude usage limit stops a run, the outcome says so and gives Claude's reset message; recover after the limit resets.

### Shared test lock

`appdev test --tail N -- COMMAND` prints only the last N lines (1-999), saves the whole output privately beside the run and exits with the command status.

Admitted tests share one lock per repository. Running a full suite by hand through `appdev test` while a run is active makes the run's tests wait, and after 480 seconds fail with exit 75. That message and `appdev status` name the holding process, how long it has held the lock, its worktree and its command.

A `start --recover` run also gets `previous-summary.md`: the earlier outcome, checkpoint note, worker reports, worktrees changed since (since the run started if it recorded no checkpoint) and, for locked worktrees, whether the locking process still runs. `clean` reports the same and never unlocks. It is private and unverified.

### Ship prepared work and clean up branches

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

### Queue runs overnight

```bash
appdev queue add --until 07:00 --recover-after-reboot 2   # start options, or: ship ...
appdev queue run        # in this terminal, or from the systemd user unit
appdev queue status
appdev queue unit       # prints a unit and how to enable it; installs nothing
appdev stop             # drains the active run and ends the queue
appdev queue cancel
```

The queue repeats one unattended run, each limited to the whole hours left, and never changes publication mode or scope. It ends at the end time (it needs at least one hour left to start a run), on `appdev stop`, on a blocked or very short run, and on any unverified run. If it was interrupted during a run it started, it waits for you, unless `--recover-after-reboot` was given, the machine really rebooted, no lock is held and no process works in the repository's worktrees; then it recovers once. A shell left open in the checkout therefore prevents recovery.

### Scratch directory and test evidence

Each run gets a mode-0700 directory under `$TMPDIR` (default `/tmp`) that the session may Read, Write and Edit; nothing else becomes writable. It is removed after a verified run unless it holds a Git repository or worktree, and otherwise kept until you or the system clears it. Checked live with Claude Code 2.1.336: writes inside succeeded for the main session and a worker, writes outside were refused.

`appdev test` records each command's result; `appdev evidence` lists the latest result of each command on the current commit when the tree was and is clean, the record is under 24 hours old and the worktree, host, tool, environment variables and lockfiles match. It is advisory: it never skips a test. Ignored files (other than the command itself), installed packages, services and time can differ without being detected. Because environment variables count, records made inside a run usually do not match from your own shell.

### Dashboard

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

### Unattended and time-limited runs

```bash
appdev start 2 --unattended --hours=8            # prepare work locally overnight
appdev start 2 --unattended --hours=8 --publish  # may also open and merge, within target policy
```

`--unattended` tells the Brain that nobody will answer: it records anything needing a person as blocked and moves to the next eligible item, and checks that `main` passes the required local gates before building on it. Without `--hours` it stops after 8 hours. `--hours=N` (1–24) works with or without it: when the time passes, the session guard creates the same drain marker as `appdev stop`. The guard acts on the next tool event, so admitted work and a long command can run past the limit. Where `systemd-inhibit` permits, an unattended run asks the system not to sleep; still check power and lid settings.

It grants no extra authority. Merging without human review happens only if the target repository's own written policy allows it; otherwise the run leaves prepared branches for you. Instructions are not enforcement, so protect `main` with required checks before leaving a publish run alone. AppDev does not restart a run that ends early, for example on a subscription usage limit or a failure.

### What stops a local run from publishing

The session guard reads shell commands and refuses recognized pushes and GitHub writes. It can be wrong, so local runs also change git's environment for the session: every push over SSH is refused whatever the URL looks like, and `pushInsteadOf` rules make pushes over HTTPS or the git protocol fail.

This is a safety net with known gaps, not a hard limit:

- A command that deliberately removes those environment variables is not stopped.
- An HTTPS or git-protocol remote with an explicit `pushurl`, or covered by a longer `pushInsteadOf` rule of your own, can still be pushed to. AppDev warns at start about what it detects; remotes added during a run are not checked.
- Tests that redirect an HTTPS URL to a local repository with `insteadOf` may find their pushes blocked.
- `gh` and API writes are limited only by the guard and by your credential. `APPDEV_LOCAL_GH_TOKEN` gives a local run a read-only token you created as `GH_TOKEN`, but a command that unsets it can still use any login `gh` has stored.

A real limit needs an account or session that holds no write credential. Publish runs are not changed.

### Monitor activity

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

### Runtime upgrades

New runs capture the launcher, guard, monitor, agent registry, routing module and master prompt into a private, per-run `runtime/` directory before launching Claude. The runtime manifest records protocol 1, an exact SHA-256 content identity, per-file hashes, and installation HEAD when available (working bytes may differ from that commit). The guard hook, worker helper path, monitor, and finalizer all use that snapshot; the files are read-only to reduce accidental edits. This is version isolation, not a sandbox or tamper-resistant storage. External status/stop still address the target Git common directory. A missing, changed, or incompatible snapshot prevents a verified checkpoint; the stop marker remains available for a known protocol even if runtime files are missing. Unknown protocol metadata requires manual recovery. Legacy runs created before snapshots still reference shared files.

Do not update the installation during startup. After a new snapshot-backed run is initialized, a compatible installation update affects only subsequent runs. Review any existing exact-path Claude permission rules for the pinned helper path before starting; do not grant blanket Bash permissions. The launcher never automatically expands those rules. Keep the existing private runtime directory until recovery evidence is no longer needed; it contains the exact prompt and code used. Do not restart an active run solely to upgrade. For a legacy run without a snapshot, wait for safe finalization before pulling new runtime code.

Each newly launched run stores `activity.log` (bounded readable lines), `events.jsonl` (raw stdout event stream) and an atomically replaced `progress.json` in the private per-run Git metadata directory. The snapshot is rewritten at most about once per second, immediately for session-init, task-state and result events, and once more when the stream ends, so finalization always reads the complete last state. Claude stderr remains on the terminal. Logs may contain sensitive data even when the display omits full tool inputs/results; do not commit, upload or share them without review. Retention is manual; raw log files grow with usage. Claude's exit code is recorded separately from monitor failure, and neither proves verified engineering completion. The monitor observes events only and adds no LLM calls or merge authority.

Stop is a graceful drain request: it writes a per-run marker without killing anything. The guard rejects new native Agent/Task dispatches and unbounded CI watches; the Brain acknowledges and checkpoints existing work. Status reports the guard, drain acknowledgment, local test lock, and final outcome. Once Claude and the monitor exit, the launcher closes new drain, acknowledgement and checkpoint admission under the transition lock before calculating its final outcome. `FINALIZING` means the outcome is being recorded; `FINALIZED` with the launcher lock still held means the outcome exists but the lock has not yet been released. A repeated earlier drain remains idempotent; a first late stop is rejected. Inspect surviving processes if the lock does not clear. Pending external CI can be reconciled after restart. A CLI exit code of zero is not success by itself: finalization also requires an observed successful CLI result event. A missing result or a result reporting an error requires recovery. Newly configured runs also require exact matching streamed tool results for observed foreground Agent/Task invocations, including child assistant parent IDs; missing or ambiguous invocation evidence requires recovery even when the task-event list is empty. A returned tool error or denial resolves the invocation only, not the assigned work. This independent evidence check does not prove process health or task acceptance, and older run records retain their original contract. `CHECKPOINT_RECORDED` is local checkpoint evidence, not proof of merges. `RECOVERY_REQUIRED` (launcher exit 3 if CLI and monitor succeeded) means terminal evidence is missing, stale or incomplete. Older runs without outcome metadata are unverified.

### Monitor completed GitHub issues

From the target application's checkout (or with the explicit `--repo PATH` selector):

```bash
appdev issues
appdev issues --today
appdev issues --watch
appdev issues --today --watch
```

This read-only operator view fetches up to 1000 open and 1000 closed issues via authenticated `gh issue list`, using the checkout's standard GitHub.com origin. It reports open issues, closures with reason `COMPLETED`, not-planned/duplicate closures, unknown closure reasons, and today's completed closures in the machine's local timezone. The detail list shows up to ten most recent completed closures in the fetched sample; `--today` restricts that detail list to today's closures. Counts are repository-wide, not attributed to an AppDev run, and may be incomplete when either query reaches its limit. Separate open/closed queries are not an atomic GitHub snapshot. `--watch` (alias `--follow`) refreshes every 60 seconds after a successful snapshot until Ctrl+C; a failed/invalid snapshot exits with an error instead of showing invented zero counts. No local run, Claude call, control lock, GitHub mutation, or metadata creation is required.

A closed-as-completed issue is **not independently verified solved**. Local-only development may leave fixes in worktrees without closing issues; other contributors may close issues. Check `appdev status --github`, `gh pr list --state merged --base main`, linked issue/PR evidence and required post-merge checks before claiming engineering completion. See the [completion gates](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md).

### Agent activity and occupancy

From a target application checkout (no additional model or network calls):

```bash
appdev agents
appdev agents --watch
# --follow is an alias for --watch; refreshes every two seconds.
APPDEV_COLOR=never appdev agents
```

The viewer separates the Brain, observed Agent/Task invocations, and unlinked native agent tasks. It shows reported/observed model versus requested model, dispatch description, last tool/phase and receipt age. Configured slots are not a pool of running agents. `ACTIVE` means recent execution/response evidence; `WAITING` means an outstanding tool result (the tool may be executing), a reported task wait or API backoff; `STARTING` is a request/queued observation. `IDLE` requires an explicit idle report, not silence. `UNKNOWN` includes nonterminal observations older than 120 seconds or from an ended run. Tool returns and terminal task events are reported evidence, not acceptance or merge verification. Counts are observed invocation states, not actual process counts; unlinked tasks are not additive. The unobserved configured cap remainder is not verified idle capacity.

New runs request optional Claude session-state events and maintain a separate observation registry in the existing private progress snapshot. No new hooks, permissions, processes, model calls or scheduling decisions are introduced. A task is joined to a call only by explicit identifiers; unavailable events on older CLI versions/older runs produce partial observations. Legacy progress snapshots expose reported agent tasks without inventing model or call identities. Waiting for the test lock or remote CI cannot yet be reliably attributed to a particular worker unless the relevant event explicitly reports it. The watcher follows one selected run, samples locks briefly, and exits when the run finishes or is superseded; Ctrl+C only stops the viewer. Run `appdev status` for the controller outcome. See the [Claude Code stream event reference](https://code.claude.com/docs/en/agent-sdk/typescript) for version-dependent fields.

### Haiku-first model routing

New runs require explicit native Agent/Task model requests, not just a default. The Brain classifies work and supplies a short description such as:

| Declared description | Required model |
| --- | --- |
| `routine: fix documentation typo` | `haiku` |
| `review: inspect parser diff` | `sonnet` |
| `complex: concurrency race` | `sonnet` |
| `escalation: failed targeted fix` | `sonnet` |

The session guard rejects missing or inconsistent class/alias requests without auto-approving anything. Haiku remains the non-forced default; explicit per-call selection wins over an agent definition and default in supported Claude Code versions. The guard checks the declared route, not actual task complexity or effective provider selection. Managed settings, allowed-model policy, installed extensions and alias resolution can still affect which model runs; do not change managed settings or force Haiku onto reviews.

`appdev agents` reports requested and observed model-family counts and MATCH/MISMATCH/UNKNOWN for observed invocations. A single invocation may use several families; counts are not token usage or subscription savings. New monitor sessions emit one ROUTING WARN per detected mismatch and retain observed families even if the worker later uses the requested model. Unknown or legacy evidence is not verification. If a mismatch appears, stop new affected dispatches and inspect effective settings/model access rather than assuming Haiku worked. See [model routing](docs/COST_AWARE_MODEL_ROUTING.md) for a controlled acceptance procedure. Existing runs retain their original admission policy; restart only after the active run is safely finalized.

### Recover interrupted work

From the target checkout:

```bash
appdev status
appdev recover
# After confirming old writers are gone and inspecting the inventory:
appdev start 2 --recover
```

The `recover` command is read-only and lists worktree HEADs, branches, locks and dirty paths. Starting after an unverified run requires the explicit `--recover` flag. The new run records all existing worktrees and references the previous run. Brain must reconcile that work before claiming replacements. The launcher does not commit, stash, reset, prune or back up file contents automatically; preserve the actual worktrees and inspect orphaned writers first. Do not run another controller against the same target from another clone/host. The local lock covers only one Git common directory and its linked worktrees. It cannot provide distributed exclusion or detect every orphan after forced termination.

If an earlier `appdev` shell function or alias exists, remove it so that the installed command is used.

The launcher runs Claude in print mode with /goal and streaming JSON output. The `/goal` text holds only the completion condition for the run's publication mode (Claude Code limits it to 4000 characters); run-specific details such as the launcher and drain-marker paths are appended to the master prompt as a "This run" section in the private `brain-prompt.md`. Output is rendered by a standard-library monitor into readable activity; raw events are retained privately as described above. It explicitly disables experimental teams, forks, nested agents, advisor, dynamic workflows and native background tasks/agent view via environment flags and session settings, sets Haiku as the non-forced default subagent model, and sets the native Agent-tool cap to developer slots + 2. The cap is not a universal process limit. Verify effective settings, real model selection and actual limits. Use scoped CLI tools and native foreground subagents, not a permanent team for every role. Actual foreground parallelism depends on Claude Code. Three slots is a proposed starting limit; reduce it on constrained hosts and increase only after measurement (the launcher accepts 1-6). Full experimental team mode is an optional separate workflow, not required by this launcher.

### Session isolation

The Brain session loads only the target's project and local settings (`--setting-sources project,local`), this run's session settings, and no MCP servers (`--strict-mcp-config`). Your user-level `~/.claude/settings.json`, `~/.claude/CLAUDE.md`, user plugins, user hooks and MCP servers are not loaded, so the run behaves the same whichever operator starts it and does not carry unrelated tools into the context. Measured with Claude Code 2.1.332 on one workstation: 153 tools, 16 MCP servers and 20 plugins without isolation; 25 tools, no MCP servers and only managed plugins with it. A live probe confirmed that the session's `--settings` hooks still fire in the Brain and inside subagents under isolation.

What this means for operators:
- Put rules the Brain must follow in the target's `CLAUDE.md`, and permission rules in its project or local settings.
- To give a target extra tools, enable an installed plugin in the target's project settings (`"enabledPlugins": {"<plugin>@<marketplace>": true}`); that still loads under isolation (verified on 2.1.332). Plugins enabled only in user settings do not. A language-server plugin matching the target's language is a useful, low-cost choice. Avoid plugins whose skills start their own subagents: the routing guard denies Agent calls without a `routine:`/`review:`/`complex:`/`escalation:` description and explicit model. Managed (organization) plugins and policies always apply.
- Git-level hooks, such as commit identity or attribution checks in your Git configuration, still run on every commit because they belong to Git, not Claude Code.
- An instruction in your user-level `CLAUDE.md` does not reach the session, including one about commit attribution (see below).
- Reasoning effort is set explicitly: `APPDEV_EFFORT=low|medium|high|xhigh|max` (default `high`) before `appdev start`.

### Commit attribution

AI attribution is off by default. Runs turn off Claude Code's own commit co-author trailer and pull request footer, and the guard refuses commit and pull request commands containing an AI co-author or "generated with" line, as well as pushes of unpublished commits that carry one (for example work prepared by an earlier run). To have attribution, ask for it in the target's `.claude/settings.json` or `settings.local.json` with a non-empty `attribution` text or `"includeCoAuthoredBy": true`. Human co-authors are not affected.

The guard reads commands, so this is a safety net: a message taken from a file (`git commit -F FILE`, `gh pr create --body-file`) is not read at that step, such a commit is caught only at push when the guard can tell what is pushed, and other tools' wording may not be recognized. Use a Git hook where it must never happen.

### Reuse native Claude Code capabilities

Local-only experimental pilot options use native Claude configuration and installed plugins, not a new execution framework:

```bash
# Run from a disposable authorized target, after reviewing the plugin.
claude plugin install pr-review-toolkit@claude-plugins-official --scope local
appdev start 1 --review-specialist=code-reviewer
# Separate experiments; review prerequisites and effective managed settings first.
GH_TOKEN=... appdev start 1 --native-sandbox  # a scoped token: the sandbox cannot reach the keyring
appdev start 1 --native-metrics  # requires a trusted local OTLP receiver
```

The options request a selected official foreground Sonnet reviewer, the native Bash sandbox, or metrics-only native OpenTelemetry to loopback. They do not install extensions, provision a collector or change target settings. They are rejected with `--publish`. All three passed a first live acceptance with Claude Code 2.1.336 on a disposable target; the [results](docs/NATIVE_CLAUDE_CODE_REUSE.md#8-live-acceptance-results-2026-12-04) list what was proven, the fixes it led to, and the limits: metrics always carry the account's email and organization id, and a language server resolves imports against the shared checkout rather than the task worktree. Keep required independent review and existing gates; use the native plugin CLI for language servers. See the guide below for limitations.


Prefer native telemetry, language-server plugins, bundled skills and sandboxing over custom equivalents. See the [native capability reuse and compatibility guide](docs/NATIVE_CLAUDE_CODE_REUSE.md) for opt-in recipes, version constraints and acceptance gates. Dynamic workflows remain disabled inside AppDev because their separate scheduler, retry behavior and publication paths are not yet covered by the current foreground contract; the existing `Workflow` tool denial remains in place. Do not enable all official plugins by default.

## What happens

The Brain audits the existing backlog and PRs, sets dependency-aware work packets, assigns isolated implementation tasks, dispatches independent work as capacity becomes free, and integrates only eligible reviewed/tested PRs. Local tests are targeted at development checkpoints; expensive suites run on existing CI. Full regressions run when required, risk warrants, or at appropriate scheduled/release gates. See the [enterprise testing policy](docs/ENTERPRISE_STAGED_TESTING.md).

## GitHub integration

GitHub is the source of truth for existing Projects V2, epics, child issues, dependencies, milestones, PRs and CI. The Brain uses authenticated gh/API calls and discovers real board fields, permissions and branch policies before making changes. No separate GitHub service is required. See the [integration contract and live acceptance checklist](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract). Publish runs, including `ship`, have opened and merged pull requests after CI checks on real GitHub ([issue #1](https://github.com/MSKazemi/appdev/issues/1), [issue #32](https://github.com/MSKazemi/appdev/issues/32)). Projects write access has not been validated. The launcher delegates GitHub operations to Claude; it is not an independent enforcement engine.

## Local test admission and graceful shutdown

Startup now records `STARTING` and performs initial inventory without holding the transition lock. A drain requested before startup admission cancels the launch without running Claude and leaves an unverified startup record for reconciliation. New snapshot-backed checkpoints use a two-phase protocol: record an admission token under the control lock, inspect worktrees outside it, then validate the token, active run and drain state before saving evidence. A subsequent tool call or a newly requested drain invalidates the pending checkpoint; retry with the correct reason. Transition lock waits are bounded (5 seconds for ordinary commands/hooks, 10 seconds for finalization); a contention error is not successful admission. Git inspection itself may still take time, and the launcher does not cancel already-admitted work or guarantee a bound on all external commands.

All admitted local test commands share a Git-common-directory lock. For example, from a Python application's intended worktree:

```bash
appdev test -- uv run pytest tests/test_example.py
```

From elsewhere, enter the worktree in the same command: `cd /path/to/worktree && appdev test -- uv run pytest`. Inside a run, workers use the run's own copy of the launcher by its absolute path. Only this form is accepted: one plain path (no quotes, `$` or other shell syntax) and no further chaining.

The command hook denies recognized direct test invocations (e.g. `pytest`, `uv run pytest`, `python -m pytest`, common package test commands) and points to this wrapper. The wrapper waits up to 480 seconds (`APPDEV_TEST_LOCK_WAIT` changes this) to acquire the lock, exits 75 on acquisition timeout, and otherwise returns the test command's status. It serializes test commands, not subprocesses inside one suite; select test-worker counts appropriate to the host. A test command can still be interrupted by CLI/OS limits. Use targeted tests and existing CI whenever the target permits; never skip mandatory local tests.

`RUNNING` -> `DRAIN_REQUESTED` -> guard observation -> `DRAIN_ACKNOWLEDGED` (Brain calls `ack`) -> complete/checkpoint admitted work -> final checkpoint and Stop hook -> `CHECKPOINT_RECORDED` or `RECOVERY_REQUIRED`. No automatic process killing. The hook rejects ordinary new Agent/Task dispatches after the request, disables selected alternative background paths and requires known CI watches to use a 30/60-second foreground timeout before drain. During drain use CI snapshots and record pending jobs instead of watching. Known CI watches and detached/session-launch commands are denied through the local test wrapper as well; the hook also rejects recognized grouped shell background operators. The hook classifies nested `sh`/`bash`/`dash`/`zsh`/`ksh -c` scripts (including through simple `env`/`timeout`/`nice` prefixes and inside the test wrapper) and executable `$(...)` or backtick substitutions the same way as top-level commands. Single-quoted or escaped backticks are treated as literal text. Commands it cannot classify, such as an unterminated quote, a `-c` without a script, or nesting deeper than four levels, are denied. `before.json`, `checkpoint.json`, `after.json` and `outcome.json` retain worktree metadata and the reported recovery note in the private run directory. Subsequent tool calls invalidate a terminal checkpoint; interrupted task events remain sticky in the monitor.

The launcher uses session-specific `--settings` with command hooks, without modifying target or user settings or auto-approving tools, and isolates the session from user-level settings, plugins and MCP servers (see [Session isolation](#session-isolation)). Check that status shows `Guard: startup observed` on a new run. These controls are not an OS security sandbox or an exhaustive shell parser. Arbitrary scripts, indirect commands, other sessions, manual terminal activity, unmanaged MCP operations and managed settings may bypass or restrict them. Local mode denies recognized Git/GitHub writes and MCP calls, but it is not credential isolation. `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS` does not cover MCP tasks, which Claude Code can still run in the background. The guard denies MCP tools only in local mode, so in publish mode a background MCP task can outlive a graceful drain. Do not use the launcher as a security boundary or on untrusted repositories. A successful checkpoint compares worktree HEAD/status metadata, not content hashes or copies. An API error, CLI hook continuation limit, crash or VM failure can still interrupt work. Missing final evidence produces an unverified outcome rather than a false graceful success. A live test must validate hook firing, model routing, permissions, foreground concurrency and actual shutdown behavior.

## Files

| File | Purpose |
| --- | --- |
| [AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) | Canonical enterprise operating instructions |
| [bin/appdev](bin/appdev) | Check/start/status/logs/stop/recover/test launcher |
| [bin/appdev_guard.py](bin/appdev_guard.py) | Session hook, test admission and checkpoint outcome controls |
| [bin/appdev_monitor.py](bin/appdev_monitor.py) | Local event rendering and best-effort progress snapshot |
| [bin/appdev_agents.py](bin/appdev_agents.py) | Read-only agent observation registry and `appdev agents` viewer |
| [bin/appdev_routing.py](bin/appdev_routing.py) | Declared model-routing policy and model-family evidence |
| [bin/appdev_clean.py](bin/appdev_clean.py) | Branch and worktree cleanup |
| [bin/appdev_dashboard.py](bin/appdev_dashboard.py) | Static dashboard page and its data |
| [bin/appdev_evidence.py](bin/appdev_evidence.py) | Advisory test evidence by commit |
| [bin/appdev_queue.py](bin/appdev_queue.py) | Bounded, reboot-safe run queue |
| [bin/appdev_report.py](bin/appdev_report.py) | `appdev branches` and `appdev retro` reports |
| [install.sh](install.sh), [scripts/update.sh](scripts/update.sh) | Per-user installation and updates |
| [scripts/check-release.sh](scripts/check-release.sh) | Offline regression gate and opt-in release secret scan |
| [CHANGELOG.md](CHANGELOG.md) | Notable changes |
| [tests/test_appdev.sh](tests/test_appdev.sh) | Offline launcher regression tests |
| [tests/test_appdev_guard.py](tests/test_appdev_guard.py) | Cross-worktree lock and guard regression tests |
| [ENTERPRISE_STAGED_TESTING.md](docs/ENTERPRISE_STAGED_TESTING.md) | Test tiers, CI sharding, risk gates and measurement |
| [Agent team architecture](docs/AGENT_TEAM_ARCHITECTURE.md) | Extended roles and optional team design |
| [Development and merge workflow](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Issue/PR quality gates and [native GitHub integration contract](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract) |
| [Cost-aware model routing](docs/COST_AWARE_MODEL_ROUTING.md) | Haiku-first routing and advisor research |
| [AWS setup](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Optional future recovery infrastructure |

## Contributing and license

AppDev is an independent open-source project by Mohsen Seyedkazemi Ardebili. It is not affiliated with, sponsored by or endorsed by Anthropic, GitHub or AWS. Claude and Claude Code are trademarks of Anthropic; their services and CLI terms, including those for Claude Code, apply independently.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the offline development workflow and [SECURITY.md](SECURITY.md) for vulnerability reporting and limitations. AppDev is licensed under the [Apache License 2.0](LICENSE); see [NOTICE](NOTICE).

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

## Validation and status

Run offline wrapper tests and the release-check regression suite without a live Claude subscription or GitHub mutation, from the AppDev checkout:

```bash
bash scripts/check-release.sh --offline
bash tests/test_release_check.sh
```

The same commands run in GitHub Actions, together with ShellCheck (warnings and errors) and Ruff (the correctness rules in `ruff.toml`), each pinned by version and checksum. Main-branch runs also use a full checkout and a checksum-pinned Gitleaks release to execute the existing release checker; secret findings and scan logs are not published as artifacts or printed in public CI. Maintainers preparing a release should also run the opt-in full-history check, `bash scripts/check-release.sh --release` (requires Gitleaks, a clean `main` equal to the fetched `origin/main`, and full history), and review remote refs, issues, author metadata and license rights before publishing. The offline checker is not a live orchestration test.

These checks run fake Claude and GitHub CLIs. They cover argument and preflight guards, admission, locking, drain, checkpoint, monitor and exit semantics, but they do not prove Claude's real scheduling, permissions, model selection, drain compliance, or CI and merge behavior. The CI workflow is the current record of which checks pass; see [CHANGELOG.md](CHANGELOG.md) for changes. First live pilot: a disposable authorized repository with multiple independent issues, existing CI and a stop request while work and CI are active. Verify that no new issues are claimed, current work is safely finished or checkpointed, and main stays healthy. Measure throughput and resource use before scaling to real applications.

Other documents are optional references; the master prompt and this README take precedence. More automation is justified only by observed problems.

Official references: [Claude Code /goal](https://code.claude.com/docs/en/goal), [CLI reference](https://code.claude.com/docs/en/cli-reference), [subagents](https://code.claude.com/docs/en/sub-agents), [permission modes](https://code.claude.com/docs/en/permission-modes).

Native controls reference: [Claude Code environment variables](https://code.claude.com/docs/en/env-vars), [subagents](https://code.claude.com/docs/en/sub-agents), [command hooks and Stop evidence](https://code.claude.com/docs/en/hooks), [session settings](https://code.claude.com/docs/en/settings). Previous research/observations are historical; this README and the updated master prompt describe the current runtime.
