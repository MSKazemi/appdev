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

## Native GitHub integration contract

Audit date: 2026-11-28 (Europe/Rome). Inspected the shared pipeline repository on main at `916a56a894b3131554bae2c194d2e35dabbe5a7c`: the launcher invokes Claude Code with the master prompt and requires gh; the master prompt already defines dependency-aware planning, issue/PR linkage, review, staged CI, serialized merges and graceful drain. The launcher does not itself call GitHub APIs or enforce project field updates/CI gates. There is no separate GitHub integration service and none is required initially. No open issues or PRs were returned in the shared pipeline repository; no application target or its live GitHub board/CI was inspected. The following contract makes the existing CLI-driven integration explicit; it is not proof of runtime integration.

### Startup: discover the actual project and its authority

Use the intended application checkout and explicit owner/repo for all GitHub operations. Verify authenticated identity, origin, default/integration branch, repository permissions and branch/ruleset policy. Do not select or mutate other repositories merely because their items are visible on a multi-repository board. Read existing issue/epic/milestone and project conventions; preserve their IDs, statuses, priority labels, iteration fields and current human/agent assignments. GitHub does not require every team to use identical epic labels or field names.

Read the linked/selected Projects V2 board, its fields and options, existing items, and native issue status sync/automations where supported. Discover the board owner and number from actual links or configuration. If several boards plausibly match, use the repository's existing documented board; otherwise record the ambiguity and do not write to a guessed board. Query with sufficient limits or pagination (CLI lists often default to 30 items). Map the semantic stages Ready, In Progress, Review/Testing, Blocked and Done onto existing options; do not create or rename fields just to enforce this vocabulary. If the board's automations already transition a field, reconcile rather than duplicate or fight them.

Example read-only CLI commands; substitute verified values:
```bash
gh auth status
gh repo view "$REPO" --json nameWithOwner,defaultBranchRef,viewerPermission
gh project list --owner "$PROJECT_OWNER" --format json --limit 100
gh project field-list "$PROJECT_NUMBER" --owner "$PROJECT_OWNER" --format json --limit 100
gh project item-list "$PROJECT_NUMBER" --owner "$PROJECT_OWNER" --format json --limit 1000
gh issue list --repo "$REPO" --state open --limit 100 --json number,title,labels,assignees,milestone,url
gh pr list --repo "$REPO" --state open --limit 100 --json number,title,isDraft,headRefOid,baseRefName,url
gh api --paginate "repos/$REPO/milestones?state=open&per_page=100"
gh api --paginate "repos/$REPO/issues/$ISSUE/sub_issues?per_page=100"
gh api --paginate "repos/$REPO/issues/$ISSUE/dependencies/blocked_by?per_page=100"
gh workflow list --repo "$REPO"
```
The finite list limits above are examples, not guarantees of completeness; paginate larger boards/repositories. Use native parent/child/dependency APIs where available, including parent lookup when needed. Respect both explicit native blocking edges and documented dependencies. A parent epic is not itself an implementation-ready task when unresolved child work exists. A 403/404 or incomplete query is unknown, not an empty dependency list. Check inaccessible prerequisites before treating work as ready.

For GitHub CLI OAuth authentication, Projects commands require appropriate project scope (the documented read/write scope is project); an authorized owner may grant it once via `gh auth refresh -s project` when needed. Fine-grained tokens/GitHub Apps have their own repository and project permissions; verify actual access and organization restrictions. Do not expand scopes, reveal tokens or switch credentials autonomously. Read/write permissions and Claude's scoped tool permissions are separate. If required access is missing, record the affected operations as blocked; continue only work whose prerequisites and verification remain known.

### Status and evidence synchronization

| Brain event | Existing native records |
| --- | --- |
| Claim eligible issue | Record run/worker ownership, scope, base SHA; transition mapped status to in progress when authorized |
| Work ready | Create/update one linked PR; record head SHA, test evidence; mapped review/testing status |
| CI or review failure | Keep issue open; record specific finding and next action; fix before merging |
| Dependency or approval blocker | Record precise blocker; use existing blocked status/label if present |
| Verified merge | Record merge SHA and CI/test/review links; update status only after Definition of Done |
| Epic or milestone progress | Derive from verified child issues and remaining acceptance requirements, never close parent solely from one merged child |
| Drain | No new issue claims; reconcile active PRs/checks, blocked work and completed items |

Only Brain owns claim/status/merge coordination. Worker roles report results; do not impersonate GitHub reviewers or assign nonexistent agent identities. Use real project item IDs/field IDs/option IDs, or the supported name-based gh syntax, not guessed values. Update only the intended item's mapped fields and re-read to verify. Use native issue closure behavior deliberately: closing keywords in default-branch PRs/commits can close issues at merge, before post-merge checks. Where post-merge verification is required, use a plain issue reference (e.g. "Related to #123") and explicitly close after verification, rather than a closing keyword or another auto-closing link. Reconcile any pre-existing automation that closes early. Preserve user priorities and milestones; do not fabricate target dates.

### CI and review: exact-commit evidence

Use existing target workflows triggered by normal PR pushes and main merges. Do not generate or replace a target's CI configuration or deployment policies merely to make integration work. Use native CLI tools for CI status and failed job logs, not repeated LLM polling. For example:
```bash
gh pr view "$PR" --repo "$REPO" --json headRefOid,baseRefOid,mergeable,mergeStateStatus,reviewDecision,statusCheckRollup,url
gh pr checks "$PR" --repo "$REPO" --required
gh pr checks "$PR" --repo "$REPO" --json name,bucket,state,link
gh run list --repo "$REPO" --commit "$HEAD_SHA"
gh run view "$RUN_ID" --repo "$REPO" --log-failed
```
Inspect actual required-check names and protection/rulesets separately; an empty checks list is not proof of success. Pending checks (including gh exit status 8), missing evidence, failures and unresolved mandatory approvals are not merge-ready. Treat skips/cancellations according to explicit policy and require the aggregate quality gate to confirm all applicable required stages ran. Use bounded CI watches or existing event support (preview gh event listen only where available); always re-read state after events/reconnects. Apply the staged testing guide to avoid duplicating expensive suites.

Brain verifies exact PR head, independent review, required integration candidate/base and approvals. If using gh pr merge, include the documented `--match-head-commit "$HEAD_SHA"` guard and the repo-authorized merge method or queue behavior. The head guard is not a base-commit guard. Recheck current base/queue candidate and rely on proper server-side protections; never use --admin, force-push or assume that a CLI success means an actual merge when auto-merge/queueing is enabled. Confirm the final merged state and resulting commit, then check main's required verification. Freeze ordinary integration if main regresses.

The launcher normally operates from an authenticated development VM, not inside GitHub Actions. If a future deployment uses an Actions GITHUB_TOKEN, verify trigger behavior: most events it creates do not start other workflows and certain automated PR events require workflow-run approval. Do not use token workarounds to circumvent approval. Existing CD may deploy through its own authorized rules; do not trigger production deploys or change environment protections automatically.

### First live validation (not yet executed)

Run against a disposable authorized application repository with an existing Project, parent epic, at least two ready independent issues, one dependent issue, real PR CI and an appropriate protected main policy. Verify:
- Correct board/field discovery, native sub-issue and blocker traversal, no duplicate work and no edits to unrelated board items.
- Two parallel workers complete assigned changes; statuses, PR links and exact-SHA evidence match actual state; blocked issue is not started prematurely.
- CI failure and missing approval stop the affected merge; corrected PR receives fresh checks and independent review; current-base integration and main are verified.
- Drain while CI is active: no new issue claim, active work completes or safely checkpoints, actual board/PR state is reconciled.
- Restart reconciles prior PRs and blockers without duplicate claims; one epic/milestone reflects only verified work.
- Authentication without Projects write access reports the limitation without fabricating updates. No secrets, branch protection changes, paid resources or unauthorized deploys.

Until these checks pass on the target, describe GitHub integration as CLI-driven and specified, not a fully validated enterprise runtime. No additional database or plugin is needed for this pilot.

### Official references

- [GitHub CLI Projects](https://cli.github.com/manual/gh_project), [project fields](https://cli.github.com/manual/gh_project_field-list), [item list](https://cli.github.com/manual/gh_project_item-list), [item edits](https://cli.github.com/manual/gh_project_item-edit)
- [Sub-issues](https://docs.github.com/en/rest/issues/sub-issues), [issue dependencies](https://docs.github.com/en/rest/issues/issue-dependencies), [issue status sync](https://docs.github.com/en/issues/tracking-your-work-with-issues/learning-about-issues/about-issue-statuses)
- [Issue/PR linkage](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/linking-a-pull-request-to-an-issue)
- [PR checks](https://cli.github.com/manual/gh_pr_checks), [merge](https://cli.github.com/manual/gh_pr_merge), [event listening](https://cli.github.com/manual/gh_event_listen)
- [GitHub Actions token and triggers](https://docs.github.com/en/actions/concepts/security/github_token)
