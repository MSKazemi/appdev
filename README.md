# AppDev — Autonomous Development Pipeline

**Experimental alpha · Linux · Claude Code · GitHub**

AppDev works through your GitHub backlog with Claude Code on your own Linux machine. A Sonnet supervisor picks eligible issues, hands them to Haiku and Sonnet workers in separate Git worktrees, has the work tested and independently reviewed, and leaves you prepared branches, or pull requests if you allow publishing.

The goal is more **verified engineering work per unit of model usage**, not more agents or more automatic merges. It needs no extra service, database or Kubernetes cluster.

> **Alpha. Try it on a trusted, disposable project first.** The default local mode does not publish, but it is **not a security sandbox**. Never give it production or administrator credentials. See [safety and limits](#safety-and-limits).

## Quick start

**1. Install** (for your user only, no `sudo`; read the script before running it):

```bash
curl -fsSLo appdev-install.sh https://raw.githubusercontent.com/MSKazemi/appdev/main/install.sh
less appdev-install.sh
bash appdev-install.sh
```

**2. Check your project.** Run this in the project's folder, not in AppDev's:

```bash
cd ~/projects/my-app
appdev check
```

You want `PREFLIGHT_OK`. The check also prints a permission rule with your project's path. Add it, with the rules your Git, test and `gh` commands need, to the project's `.claude/settings.local.json` (or the shared `.claude/settings.json`):

```json
{"permissions": {"allow": ["Bash(/home/you/my-app/.git/appdev/*)"]}}
```

Rules saved only in your user-level Claude settings do not apply to runs.

**3. Start a run** on one issue, in local mode:

```bash
appdev start 1 --issues=12
```

**4. Watch it**, from a second terminal in the same project:

```bash
appdev status           # what is going on, and what to do next
appdev logs --follow    # live activity
appdev stop             # finish the current work, then stop
```

**5. Review, then publish if you want to:**

```bash
appdev branches                      # work prepared on this computer
appdev ship --branches=fix/my-issue  # push, open a pull request, merge if your rules allow
```

## Requirements

- Linux with Bash, a modern Git, `flock` (util-linux), Python 3 and the GitHub CLI `gh`.
- Claude Code 2.1.261 or later, signed in with a first-party subscription.
- A project on GitHub.com (HTTPS or SSH origin) whose default branch is `main`.

Details are in [setting up a project](docs/USER_GUIDE.md#quick-start-on-an-existing-linux-development-vm).

## How it works

```mermaid
flowchart TD
    O[You] --> L[appdev]
    L --> B[Sonnet supervisor]
    B --> G[GitHub backlog and CI]
    B --> W1[Worker in its own worktree]
    B --> W2[Worker in its own worktree]
    W1 --> T[Shared test lock]
    W2 --> T
    T --> R[Independent review and required checks]
    R --> P[Prepared branches]
    R -. "only with --publish or ship" .-> M[Pull request and merge, within your rules]
    L --> S[Private logs and checkpoints]
```

This is the intended workflow. It does not guarantee isolation or how many models run at once.

- **Scheduling:** the supervisor reconciles issues, dependencies and pull request state, and gives independent tasks to workers.
- **Model routing:** Haiku for small low-risk work, Sonnet for complex work and review.
- **Testing:** targeted tests locally, one at a time across worktrees; heavy suites on your existing CI.
- **Recovery:** a run that cannot be verified says so (`RECOVERY_REQUIRED`) and keeps your worktrees.

## Commands

| Command | What it does |
|---|---|
| `appdev check` | Read-only preflight of the project |
| `appdev start [1-6]` | Run with that many developer slots, local mode |
| `appdev start 2 --publish` | Run that may push, open pull requests and merge, within the project's rules |
| `appdev status` | State, reason, running agents, unmerged work, next commands |
| `appdev agents --watch` | What each worker is doing |
| `appdev dashboard --watch --github` | A local HTML page with the same picture |
| `appdev logs --follow` | Readable activity feed |
| `appdev issues --today` | Open and completed GitHub issues |
| `appdev stop` | Graceful stop; kills nothing |
| `appdev recover` | Read-only inventory after an interrupted run |
| `appdev start 2 --recover` | Continue after you have inspected it |
| `appdev branches` / `appdev retro` | Prepared work / friction in past runs |
| `appdev ship` | Publish work that is already prepared |
| `appdev clean` | Preview branch cleanup; `--yes` deletes |
| `appdev update` | Update AppDev |

`appdev help` lists every option. The [user guide](docs/USER_GUIDE.md) explains each in detail.

## Longer runs

```bash
appdev start 2 --unattended --hours=8      # prepare work overnight, publish nothing
appdev queue add --until 07:00 2           # repeat bounded runs until a time
appdev queue run
```

Long runs can use up your Claude subscription limit; AppDev then stops and reports it. See [unattended runs](docs/USER_GUIDE.md#unattended-and-time-limited-runs) and the [queue](docs/USER_GUIDE.md#queue-runs-overnight).

## Safety and limits

- **Local mode is a safety net, not a boundary.** A guard refuses recognized pushes and GitHub writes, but it reads commands and can be wrong. See [what stops a local run from publishing](docs/RUNTIME_REFERENCE.md#what-stops-a-local-run-from-publishing).
- **Publishing never waives your rules.** Human review, CI and branch protection still apply. Protect `main` with required checks before leaving a publish run alone.
- **A finished run is not proof.** `CHECKPOINT_RECORDED` is local evidence; confirm merges and CI on GitHub.
- **No AI attribution unless you ask for it.** See [commit attribution](docs/USER_GUIDE.md#commit-attribution).
- **Do not let untrusted issue or pull request text direct the work.**

What has been tried live, on disposable targets: multi-agent runs, graceful stop and restart ([#1](https://github.com/MSKazemi/appdev/issues/1)), publishing and `ship` against real GitHub ([#32](https://github.com/MSKazemi/appdev/issues/32)), and recovery after one run killed mid-work in local mode ([#51](https://github.com/MSKazemi/appdev/issues/51)). **Not confirmed:** the overnight queue across a real reboot, recovery with a test running at the moment of a kill, and GitHub Projects write access.

## Install options and updates

AppDev is installed into `~/.local/share/appdev` and linked as `~/.local/bin/appdev`.

```bash
bash appdev-install.sh --main     # follow the main branch instead of releases
appdev version                    # what is installed, and where
appdev update --check             # is there a newer version?
appdev update                     # install it
appdev update --main              # switch to unreleased changes (--release switches back)
```

Updates never run by themselves. They refuse to overwrite local changes in the installation, and runs already started keep their own pinned copy; do not update while a run is still starting. To uninstall, remove `~/.local/bin/appdev` and `~/.local/share/appdev`. Run history stays in each project's `.git/appdev/`.

To develop AppDev itself, clone the repository and run `./bin/appdev`.

## Documentation

| Document | Contents |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Setup, every command, monitoring, recovery, attribution, first live pilot |
| [Runtime reference](docs/RUNTIME_REFERENCE.md) | Guard, drain protocol, run records, validation, source files |
| [Master prompt](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) | The supervisor's operating instructions |
| [Testing policy](docs/ENTERPRISE_STAGED_TESTING.md) | Test tiers, CI sharding, risk gates |
| [Model routing](docs/COST_AWARE_MODEL_ROUTING.md) | Haiku-first routing |
| [Development and merge workflow](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Issue and pull request gates, GitHub integration |
| [Native Claude Code reuse](docs/NATIVE_CLAUDE_CODE_REUSE.md) | Plugins, sandbox, metrics and their live results |
| [Agent team architecture](docs/AGENT_TEAM_ARCHITECTURE.md) | Optional extended roles |
| [AWS setup](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Optional recovery infrastructure |
| [Changelog](CHANGELOG.md) | Notable changes |

## Contributing and license

AppDev is an independent open-source project by Mohsen Seyedkazemi Ardebili. It is not affiliated with, sponsored by or endorsed by Anthropic, GitHub or AWS. Claude and Claude Code are trademarks of Anthropic; their services and CLI terms, including those for Claude Code, apply independently.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the offline development workflow and [SECURITY.md](SECURITY.md) for vulnerability reporting and limitations. AppDev is licensed under the [Apache License 2.0](LICENSE); see [NOTICE](NOTICE).
