# AWS Setup and Continuous Operation

> Current default: the [enterprise master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md), [appdev launcher](../bin/appdev), and [staged testing policy](ENTERPRISE_STAGED_TESTING.md) take precedence. Begin with a Sonnet Brain and up to three isolated parallel development slots, on-demand QA/review, existing CI, and cooperative drain. This guide retains useful extended research; custom databases, permanent teams and additional infrastructure are optional, not startup requirements.

Status: proposed infrastructure design; not deployed or tested on an AWS VM.

## 1. Interactive startup

Prerequisites: existing authorized development VM, Git and GitHub CLI access, target repo checkout, authenticated Claude Code subscription, repository test tools, adequate CPU/RAM and disk. Do not place credentials in the repository or command logs.

```bash
claude --version
gh auth status
git remote -v
git status --short
export CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
claude --model sonnet
```

Run from the target application's root. Provide the [master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md). Verify the Sonnet Brain, each teammate's requested and actual model, and actual team creation; agent teams are experimental and availability depends on the installed client and configuration. Configure permissions with scoped allow/deny rules according to the repo and environment; do not globally disable permission safeguards.

## 2. Persistent runtime architecture

| Component | Proposed technology / responsibility |
| --- | --- |
| Host | Existing AWS EC2 development VM, non-root service account |
| Process supervisor | systemd user service with bounded restarts and backoff |
| Scheduler | One Brain controller per target repository; deterministic event loop and leases |
| Execution | Haiku-first workers, Sonnet Brain/review; interactive teams or supported headless subagents / managed worker sessions |
| Isolation | Git worktrees and approved short-lived PR branches |
| State | SQLite with transactional claims and checkpoints |
| Project integration | GitHub CLI/API and existing Projects V2 fields |
| CI | Existing GitHub Actions or target CI system |
| Monitoring | Structured logs, heartbeat, task/queue metrics |
| Merge | Single serialized integration controller |

A prompt alone cannot survive VM restarts, exhausted model quotas, terminal exits or connectivity loss. A headless invocation is not automatically an agent team. Verify actual capabilities, authentication, subscription usage and permissions before implementing a supervisor.

## 3. Durable state and scheduling design

Use a private local state directory, outside tracked source files. Store repo identifier, task ID, issue/PR reference, state, owner, lease, heartbeat, worktree, base/head/merge SHAs, retry count, next eligible time, blocker and evidence references. Do not store credentials. Use transactional claims with one active controller lock per repository.

Initial proposed defaults (tune to observed workload): up to four teammates plus Sonnet Brain, with Haiku-first routing and Sonnet code review, at most two new implementation PRs in flight, 60–120 second heartbeat where supported, bounded retry backoff and three attempts before recording a blocker. Respect actual model usage and system limits. Never switch to metered API billing or create additional paid infrastructure without authorization.

On boot: acquire controller lock; inspect unfinished tasks and active workers; fetch GitHub and reconcile branches, PRs and evidence; recover safe expired leases; resume work. On normal operation: prioritize broken main and ready PRs, assign eligible tasks, handle events, persist checkpoints, and idle when nothing is ready. On shutdown: stop claiming work, checkpoint and stop workers safely. Provide a persistent operator stop switch.

## 4. Implementation milestones (proposed)

1. Read-only preflight and target-repository discovery.
2. Task state machine, SQLite schema, transactional claim/lease and recovery tests.
3. Mixed-model worker adapter, isolated worktrees, risk-aware routing, role/task handoffs and resource/usage limits.
4. GitHub reconciliation, independent review and CI evidence capture.
5. Serialized merge controller with stale-evidence rejection and post-merge validation.
6. Persistent service, controlled idle, structured logs, recovery drills and documentation.

## 5. Acceptance tests before unattended operation

Use a disposable authorized test repository and sandbox first. Verify that two agents cannot claim the same task; conflicting paths are serialized; worker crashes and VM/controller restart recover without duplicate changes; stale reviews/checks prevent merging; a failed test or mandatory approval blocks only its PR; broken main freezes ordinary merges; rate limits pause safely; an operator stop prevents new work; credentials do not enter logs; and no infrastructure or billing changes occur unexpectedly.

Do not deploy the persistent service or claim continuous operation until these checks are demonstrated. Use the existing VM and approved test environment; paid resources and irreversible production operations require separate authorization.

## References

- [Claude Code settings](https://code.claude.com/docs/en/settings)
- [Claude Code agent teams](https://code.claude.com/docs/en/agent-teams)
- [Claude Code troubleshooting](https://code.claude.com/docs/en/troubleshooting)
- [Master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md)
