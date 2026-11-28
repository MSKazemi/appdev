# Continuous Development, Testing, Review and Merge Workflow

> Current default: the [enterprise master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md), [appdev launcher](../bin/appdev), and [staged testing policy](ENTERPRISE_STAGED_TESTING.md) take precedence. Begin with a Sonnet Brain and up to three isolated parallel development slots, on-demand QA/review, existing CI, and cooperative drain. This guide retains useful extended research; custom databases, permanent teams and additional infrastructure are optional, not startup requirements.

## Initial reconciliation

Discover the authorized target, read its repository policies and CI, inspect main HEAD and working tree, existing PRs, checks, reviews, GitHub Projects, epics, milestones and issues. Prefer work that repairs broken main, addresses critical defects, finishes eligible existing PRs or unblocks milestone work. Respect dependencies, deduplicate tasks and preserve unrelated user changes. Record unverified or inaccessible items.

## State machine

```mermaid
flowchart TD
    A[READY] --> B[CLAIMED]
    B --> C[IMPLEMENTING]
    C --> D[PR_OPEN]
    D --> E[QA and REVIEW]
    E -->|Failures or findings| F[FIX_REQUIRED]
    F --> C
    E -->|All gates pass| G[MERGE_READY]
    G --> H[MERGING]
    H --> I[MAIN_VERIFIED]
    I --> J[DONE]
    I -->|Regression| K[Freeze ordinary merges and recover main]
    B -->|Unresolved dependency| L[BLOCKED]
    C -->|Transient failure| N[RETRY]
    N --> B
    L -->|Dependency resolved| A
```

A completed worker is available for another eligible packet as soon as its handoff is persisted. Keep review and integration moving; do not generate new PRs merely to maximize developer utilization. Recheck candidate readiness when main or PR head changes.

## Merge gates

| Gate | Required evidence | Owner |
| --- | --- | --- |
| Scope and acceptance | Issue, criteria, diff and implementation evidence | Developer |
| Automated quality | Repo-defined formatting, lint, type checks, build and appropriate tests | Developer / QA |
| Independent validation | Executed acceptance, regression, integration and E2E tests where relevant | QA |
| Code and security review | Actual diff reviewed, findings resolved, review head SHA | Reviewer |
| Integration readiness | Current head/base verified, conflict-free, required checks and policy approvals satisfied | Integration |
| Serialized merge | Authorized merge method, exact verified head, merge SHA | Integration |
| Post-merge verification | Main smoke/integration checks, verified resulting SHA | Integration / QA |
| Completion | Linked evidence, project updated, issue closed only when done | Brain / PM |

A missing required check, stale evidence, unresolved blocking finding or required human approval is a blocker for that PR, not the entire team. Model choice never changes the gates: a Haiku-written code change still needs independent Sonnet semantic review; test execution and merge checks are deterministic. See [cost-aware model routing](COST_AWARE_MODEL_ROUTING.md). Never use administrator bypass, weaken checks, fabricate approvals, or force-push. A successful mock is not production evidence. If main regresses, freeze ordinary merges, diagnose, prepare a tested fix or safe revert PR and verify recovery.

## PR evidence template

- Linked issue and acceptance criteria
- Change summary, scope and out-of-scope
- Base SHA and tested head SHA
- Commands, exit codes, test counts, skips and artifact links
- Independent review findings and resolution
- Security, compatibility, migration and rollback considerations
- CI status, limitations and next action

## GitHub state reconciliation

GitHub issues, PRs and existing project fields are authoritative; do not invent competing project records. Respect configured status names and milestones. Link related work and record blockers or deduplicated follow-up issues. If a merge auto-closes an issue before required verification, correct its status and reopen where appropriate. Log significant autonomous decisions and assumptions.

Routine authorized development and policy-compliant merges do not require new manual confirmation. Required approvals, sensitive operations, production changes and paid resource commitments are not bypassed.

See the [master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md).
