# Changelog

Notable changes to AppDev. The project is an experimental alpha; versions follow [Semantic Versioning](https://semver.org/) pre-release conventions.

## [Unreleased]

### Fixed
- The "Work on this computer" summary left out branches without a worktree folder and listed squash- or rebase-merged branches as unfinished. It now covers every local branch, only counts those already in `main`, says whether the rest were pushed, and with `status --github` names their pull requests.
- `appdev recover` printed an inventory with no explanation. It now names the folders to look at and the commands to run next.
- While a run was active, `appdev status` suggested `appdev logs -f`, which was rejected. It now suggests `appdev logs --follow`, and `-f` is accepted as well.

### Changed
- `docs/NATIVE_CLAUDE_CODE_REUSE.md` records a live comparison with native dynamic workflows (they stay disabled), an observation of the completion rule, and versions, licences and measured usage for the reuse matrix.
- The README is now a short start page: quick start, requirements, commands and limits. The detailed sections moved to `docs/USER_GUIDE.md` and `docs/RUNTIME_REFERENCE.md`.

## [0.5.3-alpha] - 2026-12-04

### Fixed
- Turning off Claude Code's own attribution did not stop a model from typing a co-author line: a worker did, and a live `ship` published that commit. Unless the target's Claude settings ask for attribution, the guard now refuses commit and pull request commands containing an AI co-author or "generated with" line, and pushes of unpublished commits that carry one.
- README: corrected outdated statements on attribution and live validation, used the installed `appdev` command in examples, and completed the file table.

## [0.5.2-alpha] - 2026-12-04

### Added
- `docs/NATIVE_CLAUDE_CODE_REUSE.md` holds the native-first architecture, decisions for all 12 official plugins and 10 native capabilities, and the recorded live acceptance results.
- `appdev dashboard` has four views (overview, work board, branches and pull requests, runs), a *Needs you* list, the test-lock holder, pull request checks and review state, and Observed, Claimed or Verified labels on each status. It also writes the same data to a private `dashboard.json`.

### Fixed
- Runs added Claude Code's co-author trailer to target commits, which repository hooks may reject. Attribution is now off unless the target's own Claude settings set it.
- A run stopped by the Claude usage limit was not recognised as an API ending: the outcome gave only generic reasons. API endings are now also recognised by Claude Code's `terminal_reason` and status code, and a usage-limit ending is named in the outcome and in `status`, with the reset time.
- A dropped or refused connection to Claude is recognised as a transient API error, and the monitor no longer reports the model of Claude Code's own error messages as the Brain model.
- `status` starts with a plain "What is going on" summary: state, reason, running agents, unmerged and uncommitted work, final report and next commands. The same summary ends every run.
- The guard refused the run's own test wrapper when a worker reached it through `..` from its worktree; an absolute path that resolves to the launcher is now accepted.
- The README records the live acceptance of recovery after a run killed mid-work (#51) and its limits.
- Found in live acceptance of the native pilots (#6), Claude Code 2.1.336:
  - Every `--native-sandbox` run ended `RECOVERY_REQUIRED`. The sandbox shows absent protected dotfiles (`.bashrc`, `.mcp.json`, `.claude/settings.json`, ...) as `/dev/null` character devices, so a checkpoint taken from sandboxed Bash never matched the launcher's own inventory, and test evidence never counted a tree as clean. Untracked character devices are now ignored; Git cannot track them.
  - `start --native-sandbox` refuses a `gh` token kept in the system keyring: sandboxed commands cannot reach it and `gh` then gets 401/404. Export a scoped `GH_TOKEN` for the run instead.
  - A worker could run `appdev ack` or `checkpoint`; the guard now refuses drain controls from subagents (Claude Code names them in hook events).
  - Sandboxed Bash could not write the run's scratch directory; it is now the one write path a sandbox run adds.
  - `check` and `start` warn when the checkout has no Git commit identity; without one, workers chose an author themselves, sometimes copying the owner's from the history.
  - Workers are told that a language server is rooted at the shared checkout: in a task worktree, pyright resolved imports to the main checkout and reported a defined function as an unknown import.
- The dashboard read a "PR #N" mention in a pull request title as an issue that pull request works on.
- The agent registry kept only a worker's latest step, losing the dispatched task and its issue number, so the dashboard showed no issue in progress.
- The README no longer says live acceptance is open; it links the record in issue #1 and names what that record does not cover.
- The recovery summary of a killed run lists worktrees changed since that run started instead of "unknown".
- The recovery summary and `clean` say whether the process holding a worktree lock still runs.
- A checkpoint claim about one branch was also shown for any branch whose name it contained, such as `-03` for `-03b`.

## [0.5.1-alpha] - 2026-12-04

### Fixed
- `start --recover` summarized the new, empty run instead of the previous one.
- `check` prints the permission rule a run needs, and the README documents it.

### Changed
- Apache-2.0 is the confirmed license; added `NOTICE` and removed the outdated "prepared release" wording from the README.

## [0.5.0-alpha] - 2026-12-03

### Added
- Each run gets a private scratch directory outside the checkout that its workers may write; it is removed after a verified run.
- The test wrapper records results per commit; `appdev evidence` lists those still applying to the clean HEAD. It never skips a test.
- `appdev queue add --until HH:MM` repeats an unattended run, survives a reboot and can recover once if enabled; `appdev queue unit` prints a systemd user unit.
- `appdev branches` reports prepared local branches and `appdev retro` summarizes friction in past runs.
- `appdev test --tail N -- COMMAND` prints the end of the output, saves all of it and keeps the exit status.
- A recovery run receives a bounded private summary of the previous run.
- `appdev ship [--branches=...]` publishes work already prepared on local branches: commit, push, pull request and merge within target policy.
- `appdev clean [--yes] [--remote] [--worktrees]` previews or deletes branches whose content the default branch already holds, recording every deleted tip; `--clean[=remote]` runs it after a verified publish run that finished.

### Changed
- A run no longer starts new backlog branches after its first complete final report, and may rely on a verified earlier run's records for unchanged issues. Required gates on the final head stay.
- A run ending on an API error says whether it looks transient, that its last checkpoint is stale and how to recover.
- The exit-75 test-lock message and `status` name the lock holder.
- Documents that assert project status, capabilities, security or approvals are routed to Sonnet as `complex:` work.

### Fixed
- The guard no longer refuses the read-only listings `tmux ls`, `tmux list-sessions`, `screen -ls` and `screen -list`, which a recovering run uses to look for leftover sessions.
- The run prompt now warns that an unchanged isolated worktree can be removed when its worker returns.
- After a session that ends on an error, `final-report.md` keeps the earlier longer report first, under a warning, instead of leading with the error.
- A session that ends on an API error is named as such in the run outcome.

## [0.4.0-alpha] - 2026-12-03

### Installation
- `install.sh` installs AppDev for the current user; `appdev version` and `appdev update [--check] [--main|--release]` show and update the installed version.

### Security
- Local runs also configure git, through the session environment, to refuse SSH pushes and rewrite HTTPS and git-protocol push URLs, as a safety net for commands the guard misreads. It has documented gaps and is not a hard limit. `APPDEV_LOCAL_GH_TOKEN` optionally gives a local run an operator-supplied read-only GitHub token.

### Fixed
- Found by re-review: further `#` cases in array subscripts and backticks and `gh secret set`, `gh variable set` and `gh label clone` calls could slip past the guard, and a shift by a variable was wrongly denied.
- Found by a full review: the session guard now reads comments, line continuations and quoting as the shell does, and inspects `bash -o NAME -c`, `bash --norc -c`, `env -u VAR bash -c` and `bash<<'EOF'`; each could hide a push or an unlocked test run.
- The guard no longer denies local commands such as `git stash push`, `gh search`, `pip install pytest`, `ls node_modules/jest` or `command -v claude`.
- An unpaired surrogate in the final report no longer crashes the monitor, and a carriage return in a commit subject no longer crashes the dashboard.
- When a leftover process keeps the run lock, `status` and `start` name it.
- `appdev status` now says when a run ended without an outcome (for example after a power-off) and that the next start needs `--recover`; it printed only `NOT_RUNNING`.
- A short follow-up after a completion check, or a second result event, no longer erases the full report: `final-report.md` shows the newest text and keeps the longer earlier report below it.
- Found by review: `dashboard --watch` no longer ends on a briefly unreadable run state; dashboard GitHub queries are pinned to `origin`; unusual commit subjects no longer crash it; a partial "ongoing" list is not shown as empty. The test lock is no longer released by a command that reuses its descriptor, and unattended runs hold off sleep from a side process so Claude keeps the run lock.
- Long test suites were killed by Claude Code's 10-minute limit for one shell call; new runs raise the per-call maximum to 60 minutes and the default to 10.
- Workers failed with exit 75 while another suite ran, because the test lock waited only 120 seconds. It now waits 480 (`APPDEV_TEST_LOCK_WAIT`) and says that the command did not run.
- A Brain waiting on a foreground agent no longer decays to `UNKNOWN` while that agent keeps reporting.
- A blocked GraphQL query in local mode now names allowed read commands.
- Publish runs check required gates on `main` before building on it; a live run spent about 50 minutes before blocking on errors already there.

### Added
- `appdev start --unattended` runs without waiting for a person (blocked items are recorded and skipped, 8-hour default limit, system sleep held off where permitted), and `--hours=N` drains any run through the session guard after a time limit. Target review and publication policy is unchanged. Not yet exercised in a live run.
- `appdev dashboard [--watch] [--github]` writes a private, self-contained HTML overview of the current run: items needing attention, issue stages, workers, usage estimate, unmerged local branches and the final report. No server or new dependency.
- `appdev start --issues=N[,N...]` limits a run's goal and instructions to the listed issues, for any target repository.
- `appdev start --allow-opus` opts one run into a `critical:` dispatch class with `model: opus`. It stays off by default; the guard rejects it otherwise.
- Local-only native capability pilots: `--review-specialist=NAME` selects one installed official PR Review Toolkit reviewer through the foreground Sonnet route; `--native-sandbox` requests strict native Bash sandbox settings; `--native-metrics` requests native metrics-only OTLP on loopback. No plugin installation or collector deployment is automated. Status distinguishes requests from verified capability use. Offline tests cover flag parsing, generated settings, model/role/drain admission and fake-CLI shutdown; real acceptance remains open in #6.

### Added
- Read-only `appdev issues`, `--today` and `--watch` (also via `--repo PATH`) report bounded repository-wide GitHub issue counts and recent completed closures without starting Claude or creating run metadata. Closure reasons, sampling limits, local-day filtering and errors are explicit; issue closure does not establish verified integration or run attribution.

### Fixed
- Heartbeats from a long shell command no longer create phantom agent invocations with an unknown model; they now refresh the Brain or worker running the command. A live run showed six such entries beside 14 real dispatches.
- A denied test wrapper call now says the wrapper must be the whole command, instead of asking to use the wrapper that was already used. `pgrep` is no longer classified as a test run.

### Changed
- Worker and run instructions spell out the wrapper form, short plain shell calls under worktree isolation, and worktree file paths. Routing guidance names lookups, inventories, check runs and commit chores as `routine:` (Haiku) work. The effect on cost and errors is not yet measured.
- The completion condition states that a final report naming each issue or shared-blocker group is enough evidence, and that a permission denial is a blocker. Live runs on a large backlog had repeatedly resumed a finished, blocked session while the goal evaluator asked for per-issue files the session could not write.
- Explicitly disable Claude Code dynamic workflows at session startup and in the pinned session settings, in addition to the existing `Workflow` tool guard. Their separate concurrency, retries and recovery contract have not been accepted for unattended AppDev runs. Offline regressions cover the environment flag, generated settings and local/publish/drain tool admission.

### Documentation
- Add a native Claude Code capability reuse guide covering metrics-only OpenTelemetry, sandboxing, language servers, official specialist reviewers and workflow migration gates. Optional capabilities are not automatically installed or enabled.

## [0.3.2-alpha] - 2026-12-01

### Fixed
- The guard no longer denies a worker's quoted heredoc (`python3 - <<'EOF' ... EOF`, `cat > file <<'EOF'`, `git commit -F - <<'EOF'`) because its body holds an apostrophe or an `&`. A live run on a real repository showed workers writing Python through heredocs and being refused with "Use a simple, parseable foreground command". The body of a quoted heredoc is now treated as data, so a note or commit message that merely mentions a publish or test command is also allowed. Only the body is data: a heredoc read by a shell (`bash`, `sh`, `eval`, `source`, `ssh`, `xargs`), a heredoc on a line with a pipe, an unquoted delimiter (whose body the shell expands), an operator inside quotes and an unterminated body are still classified as before, and every command outside the body still is.

## [0.3.1-alpha] - 2026-11-30

### Testing
- Live publish-mode run against a real public GitHub repository ([MSKazemi/appdev-example](https://github.com/MSKazemi/appdev-example)) with real hosted Actions: both PRs were independently reviewed, merged only after the `unittest` check passed on their exact head (`--match-head-commit`), their issues closed, and `main` stayed green after each merge. A reviewer that died on a transient API network error was not counted as a review; the Brain retried it once. Routing matched on all six worker calls.
- A fresh clone of `v0.3.0-alpha` from GitHub passed the offline check and preflighted a real target.

### Documentation
- README states that AppDev is independent and not affiliated with or endorsed by Anthropic or GitHub.

## [0.3.0-alpha] - 2026-11-30

Live acceptance on real Claude Code in local, publish and real-GitHub runs, plus two startup and test-admission fixes found by those runs.

### Testing
- Live publish-mode pilot (real Claude Code 2.1.332, fake `gh` with PRs, green checks and merges into a local bare remote): the security-relevant issue went first as `complex:`/Sonnet, every PR had an independent `review:`/Sonnet reviewer, workers never published, and the Brain merged both PRs with `--match-head-commit`. Requested and observed models matched on all five calls.
- Live publish-mode run against a real private GitHub repository: real PRs and independent reviews; every Actions job was refused by GitHub for an account billing reason, so the checks failed, and the Brain merged nothing and recorded the blocker with resume steps on each PR.
- Live drain while a PR's remote CI was still pending: acknowledged, nothing merged, the pending check recorded against the PR head, no new agents, other issues unclaimed.
- Two concurrent runs on distinct targets from one installation: separate state and test locks, both `CHECKPOINT_RECORDED`.
- A structured rewrite of the master prompt was A/B-tested live against the current prompt and rejected: it stopped all work on a guard denial in one round and used about 60% more Sonnet output and context in another. The current prompt stays.

### Fixed
- A run could fail at startup with "Goal condition is limited to 4000 characters": the `/goal` text embedded the launcher, drain-marker and run paths several times, so a deep target path pushed it over Claude Code's limit (seen live at 4031). The goal now carries only the completion condition (under 1000 characters, no paths); run-specific instructions are appended to the master prompt as a "This run" section in the private `brain-prompt.md`.

### Added
- The test wrapper may be entered as `cd PLAIN_PATH && LAUNCHER test -- COMMAND`. Live pilots showed the Brain and workers using this form to run tests in a worktree; the guard denied it, and in one run that stopped all work. The path must be a single plain token and nothing else may be chained; every other compound form is still classified and denied as before.
- `APPDEV_THEME=light` (default `dark`) uses darker hues in the activity log and agents viewer for light terminal backgrounds; an unknown theme is rejected.

## [0.2.0-alpha] - 2026-11-29

The Brain session is now isolated from the operator's personal Claude Code setup. **Migration:** move a target's Claude permission rules (and any `attribution` setting) from user scope into the target's `.claude/settings.json` or `.claude/settings.local.json`.

### Fixed
- In local mode a finished run could keep going for many extra turns. The native `/goal` judge read the goal's merge and main-verification wording as required, rejected the local "prepared or blocked" result and resumed the session ten times in a live pilot. The goal now opens with a completion condition stated per publication mode; local mode says merging, pushing, PRs, remote CI and main verification are not required.
- When the CLI's final result event carries no text, the monitor saves the Brain's last message as `final-report.md` and says so in the log.

### Changed
- The Brain session no longer inherits the operator's user-level Claude Code setup. It runs with `--setting-sources project,local --strict-mcp-config`, so user settings, `~/.claude/CLAUDE.md`, user plugins, user hooks and MCP servers are not loaded; the target's project/local settings and the run's session hooks still apply. On one measured workstation this cut the session from 153 tools, 16 MCP servers and 20 plugins to 25 tools, no MCP servers and managed plugins only. **Migration:** move Claude permission rules for a target from user scope into its `.claude/settings.json` or `.claude/settings.local.json`.
- Reasoning effort is now explicit: `APPDEV_EFFORT` (default `high`), validated before launch, instead of whatever the operator's user settings selected.
- `appdev logs --follow` stops by itself once the selected run is finalized, superseded or its launcher is gone, with a one-line note on stderr, instead of waiting until Ctrl+C. Raw output stays byte-exact.
- The activity log shows a task's terminal state once when Claude Code reports it twice (for example `task_updated` and `task_notification`); the event is still counted and kept in the raw log.
- The Brain's final report is saved in full to `final-report.md` (0600) in the run directory, and `appdev status` prints its path. The activity log no longer repeats a second, truncated copy of the report; a long report that differs from the Brain's last message is marked as truncated.
- The repository is renamed from `MSKazemi/aws-dev-pipeline` to `MSKazemi/appdev`. GitHub redirects the old URLs; update existing clones with `git remote set-url origin git@github.com:MSKazemi/appdev.git`. The self-target preflight refuses both names.

### Testing
- First live run of the real Claude Code CLI (2.1.332) against a disposable local repository with a read-only fake `gh`, in local mode with 2 slots and three issues (one dependent). A drain requested after the first dispatch was acknowledged, the admitted issue was finished in its own worktree, nothing new was claimed, and the run recorded `CHECKPOINT_RECORDED`. A restart reused that branch and finished the other two issues in order. Haiku routing matched on all three worker calls; a direct test command was denied by the session hook; the Git attribution hook was respected. Not covered: real GitHub, CI, publish mode and Sonnet review routing.

### Removed
- Internal review documents `docs/FINAL_READINESS_REVIEW.md`, `docs/PUBLIC_RELEASE_READINESS.md` and `docs/CLAUDE_CODE_CAPABILITY_AND_EFFICIENCY_AUDIT.md`. The operator-facing live acceptance procedure moved into the README as the "First live pilot checklist", and the README now describes the release check directly.

## [0.1.0-alpha] - 2026-11-29

First tagged alpha. It also includes all earlier launcher, guard, monitor and documentation work on `main`.

### Security
- The session guard now classifies nested shell scripts. `bash -c`, `sh -c`, `dash -c`, `zsh -c` and `ksh -c` payloads (including behind simple `env`/`timeout`/`nice` prefixes and inside `appdev test --`), and executable `$(...)` and backtick substitutions, are checked like top-level commands. Previously a publishing Git or GitHub command wrapped in `bash -c` or `sh -c` passed the local-mode publication hold. Commands it cannot classify are denied.
- The preflight refuses forks, renames and extra clones of AppDev as a target, detected by its prompt and guard files and by the installation's Git common directory, in addition to the canonical repository name.

### Performance
- The monitor throttles `progress.json` rewrites to about once per second. It still flushes immediately for init, task-state and result events, periodically during quiet periods, and once at end of stream. On a synthetic 36.6k-event, 300-agent stream, monitor CPU time fell from about 27.6 s to about 1.5 s, with identical final snapshot, activity log and raw event log.
- The guard hook reads `config.json` once per tool call instead of up to three times.

### Testing and CI
- Offline tests no longer inherit the developer's global or system Git configuration and hooks.
- The release checker syntax-checks every shell script and compiles every Python module and test.
- CI adds a static-analysis job: ShellCheck 0.11.0 (warnings and errors) and Ruff 0.17.6 (the correctness rules in `ruff.toml`), each pinned by checksum.

### Documentation
- Added this changelog and completed the README file table.
- Cite the Agent SDK run_id ordering contract at both comparisons in the monitor and agent registry.
- README notes that `CLAUDE_CODE_DISABLE_BACKGROUND_TASKS` does not cover MCP tasks, so in publish mode a background MCP task can outlive a graceful drain.

[Unreleased]: https://github.com/MSKazemi/appdev/compare/v0.5.3-alpha...HEAD
[0.5.3-alpha]: https://github.com/MSKazemi/appdev/compare/v0.5.2-alpha...v0.5.3-alpha
[0.5.2-alpha]: https://github.com/MSKazemi/appdev/compare/v0.5.1-alpha...v0.5.2-alpha
[0.5.1-alpha]: https://github.com/MSKazemi/appdev/compare/v0.5.0-alpha...v0.5.1-alpha
[0.5.0-alpha]: https://github.com/MSKazemi/appdev/compare/v0.4.0-alpha...v0.5.0-alpha
[0.4.0-alpha]: https://github.com/MSKazemi/appdev/compare/v0.3.2-alpha...v0.4.0-alpha
[0.3.2-alpha]: https://github.com/MSKazemi/appdev/compare/v0.3.1-alpha...v0.3.2-alpha
[0.3.1-alpha]: https://github.com/MSKazemi/appdev/compare/v0.3.0-alpha...v0.3.1-alpha
[0.3.0-alpha]: https://github.com/MSKazemi/appdev/compare/v0.2.0-alpha...v0.3.0-alpha
[0.2.0-alpha]: https://github.com/MSKazemi/appdev/compare/v0.1.0-alpha...v0.2.0-alpha
[0.1.0-alpha]: https://github.com/MSKazemi/appdev/releases/tag/v0.1.0-alpha
