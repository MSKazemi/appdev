# Brain-led Sonnet Agent Team Architecture

## Control and execution planes

The Brain is the only team leader and scheduler. GitHub is the authoritative work record; a durable execution ledger tracks transient agent state. Agents perform bounded, evidence-producing work packets. The Integration role is the sole merge authority within the configured repository policy.

```mermaid
flowchart TD
    G[GitHub Projects, issues, epics, PRs] --> B[Brain: Sonnet team lead]
    B --> A[Architect]
    B --> D1[Developer 1]
    B --> D2[Developer 2]
    B --> PM[Project manager]
    D1 --> Q[QA]
    D2 --> Q
    D1 --> R[Independent reviewer]
    D2 --> R
    Q --> I[Integration controller]
    R --> I
    I --> M[Verified main]
    M --> B
    B <--> L[Durable execution ledger]
    PM --> G
    Q -->|Failures| B
    R -->|Findings| B
```

All logical roles use Sonnet. Start with the Brain and four active teammates: DEV-01, DEV-02, QA and REVIEW. The Brain initially performs architecture, integration and project management; split them out if workload and capacity justify it. Do not assume one permanent Claude process per logical role. Keep a single active merge controller.

| Role | Owns | Handoff |
| --- | --- | --- |
| Brain | Prioritization, dependency DAG, leases, WIP, recovery, resource limits | Work packets, decisions, blocked-task records |
| Architect | Interfaces, design risks, dependency order, ADRs | Scoped design and acceptance criteria |
| DEV-01/02 | Implementation, unit tests, docs, review fixes | PR, exact head SHA and test evidence |
| QA | Independent acceptance, integration, regression and edge-case tests | Reproducible pass/fail report |
| REVIEW | Independent correctness, security and maintainability review | Findings tied to exact head SHA |
| Integration | CI verification, conflicts, serialized merges, main smoke tests | Merge SHA and post-merge evidence |
| PM | Issue/epic/milestone/project reconciliation and follow-ups | Linked GitHub evidence and next ready work |

## Work packet contract

Every assignment has target repository, issue ID, task ID, goal, priority, prerequisites, allowed paths, owner, lease expiry, base SHA, branch/worktree, commands, acceptance criteria, risk and expected artifacts. A worker cannot claim conflicting paths or another worker's lease. Use per-task worktrees and authorized short-lived branches in the target application; never make unrelated changes.

## Coordination rules

- On completion, send a handoff immediately; reassign idle developers without waiting for all workers.
- QA and review can run in parallel on a fixed commit. Changes invalidate affected evidence.
- Start with two implementation PRs in flight, plus existing integration work; reduce concurrency if tests, reviews, CPU, memory or model quotas become bottlenecks.
- Reconcile the task ledger with GitHub and Git on startup, after events and before retries. Reclaim stale leases only after proving the previous writer has stopped.
- Escalate a real blocker in the ledger and continue independent work. Do not create work simply to keep agents busy.
- Use supported agent teams in interactive Claude Code; use explicitly managed subagents or worker sessions if the team mechanism is unavailable. Do not silently substitute simulated roles and claim a real team exists.

See the [master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) for full operating instructions.
