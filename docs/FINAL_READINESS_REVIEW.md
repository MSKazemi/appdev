# Final readiness review and first live pilot

**Review date:** 2026-11-28 (Europe/Rome). **Scope:** MSKazemi/aws-dev-pipeline on main, pre-review commit `9a5cb07b7af33adaeea733ab9d302ef333299078`. **Decision: ready for a controlled live pilot; not yet production-certified.** This does not claim that a Claude team has run on the owner's AWS VM.

## Findings and changes

The repository has a canonical enterprise master prompt, staged-test policy, native GitHub integration contract, one Bash launcher and offline tests. No target application, board, CI run or AWS VM was authorized/available for this review. The shared repository returned no open issues/PRs or rulesets and main was reported unprotected; those findings do not establish another application's policies. No target repo settings, branches, production infrastructure, billing, or permissions were modified.

1. Reconstructed the exact existing launcher and test blobs from GitHub and checked them with git hash-object (launcher dd1b869feb2c8574b8e9cc226af0ec4990edec47, tests a02e1552d5ca02e314af32f4494ff9f5be49a97e). The existing offline tests passed.
2. Added a read-only `appdev check` and the same preflight on `start`: verify standard GitHub.com origin and push URL match, reject multiple URLs, self-target and credential-embedded URLs, minimum Claude CLI version (conservative floor 2.1.261, current version recommended), first-party subscription-style authentication, GitHub authentication, repository identity, main default branch and repository write role. Fail closed on common metered-provider environment variables, unknown subscription status, or missing access. Python 3 standard library parses Claude authentication JSON; no package installation or database. The actual auth and GitHub CLIs were simulated in tests; the version threshold and auth JSON fields are compatibility assumptions to verify on the owner's machine.
3. Added native configuration for Haiku default subagents (not forced), disabled fork/nesting, set documented Agent-tool concurrent limit to developer slots + 2 (QA/review), and appended short worker-only boundaries. This is a useful runtime constraint, not a hard cap on every possible background process; settings can override environment choices and some native mechanisms have separate limits. Only the Brain claims/merges; native caps and prompts are not a security sandbox.
4. Preserved parallelism, staged testing, independent Sonnet review, existing CI gates and graceful drain. No new orchestration service, custom database or automatic permission/billing changes.

## Reproducible offline evidence

Environment: Linux, Bash 5.2.37, Git 2.47.3, util-linux flock 2.41.5, Python 3. Claude Code and gh were not installed in the test container; the shell suite substitutes fakes and a disposable local Git repository with a linked worktree. No external API or subscription request was made. Both scripts passed bash -n, and the expanded `bash tests/test_appdev.sh` suite exited 0:

```text
PASS read-only preflight, auth/version/provider/target guards and argument validation
PASS launch contract and shared worktree lock
PASS cooperative stop and exit recording
PASS new run isolation and failure propagation
PASS pipeline self-target guard
```

Tested Git blob hashes: launcher d8b838e5379f6a438a6804f0cb385b267c877da2; tests 58c44b5e8c2cd965e9e0cf05dd964ba3806f20e3. Verify with `git hash-object bin/appdev tests/test_appdev.sh` from the pipeline checkout. Tests cover fail-closed invalid credentials/provider/role/version, repository mismatch, multiple push URLs, the read-only check, startup argument handling, native model/cap environment and worker prompt arguments, shared worktree lock, cooperative marker, separate run records and nonzero exit propagation. Fakes do not prove any LLM or GitHub side effect.

## Official documentation cross-check

- [Claude Code /goal](https://code.claude.com/docs/en/goal) explicitly supports print-mode goals and stream-json with verbose; goal completion is model-evaluated, and errors or lack of progress can pause/clear it. Headless idle behavior differs from interactive check-ins.
- [CLI reference](https://code.claude.com/docs/en/cli-reference) documents appended system/subagent prompts, dontAsk, model and stream-json arguments; [permission modes](https://code.claude.com/docs/en/permission-modes) confirms unapproved operations are denied rather than automatically granted.
- [Subagents](https://code.claude.com/docs/en/sub-agents) and [environment variables](https://code.claude.com/docs/en/env-vars) document model selection, independent context, worktree isolation, background execution, fork control, nesting, and the Agent-tool concurrent cap. The cap excludes some mechanisms and model forcing can defeat routing if overridden.
- [Authentication](https://code.claude.com/docs/en/authentication) documents subscription login and subscription OAuth setup-token, and the credential precedence of API keys, providers and gateway tokens. Auth status is not a guarantee of effective billing; confirm subscription entitlements, overage settings, credential helpers and effective configuration on the VM.
- [GitHub repo view](https://cli.github.com/manual/gh_repo_view) documents the queried fields; [Projects](https://cli.github.com/manual/gh_project), [checks](https://cli.github.com/manual/gh_pr_checks) and [merge](https://cli.github.com/manual/gh_pr_merge) support the intended CLI-driven integration. A repository write role alone does not establish token scopes, project write permission, branch protection, CI eligibility or server-side review enforcement.

## Readiness gates

| Gate | Result |
| --- | --- |
| Source and syntax | PASS (exact script blobs) |
| Offline startup, lock, drain-marker, exit tests | PASS (fake CLIs) |
| CLI syntax/feature compatibility | Documented; actual installed version not tested |
| Real Claude authentication and /goal completion | Pending VM test |
| Scoped dontAsk permissions and safe worktree creation | Pending target test |
| Real Haiku/Sonnet assignment and concurrency | Pending target test |
| Projects V2 fields, sub-issues, dependency and status writes | Pending target test |
| Real PR CI, independent review, current-base merge and main smoke | Pending target test |
| Real graceful drain during active development/CI | Pending target test |
| Subscription efficiency, throughput, test duration | Unmeasured |
| Host/process crash restart and cross-clone locking | Not guaranteed; manual reconciliation required |

## How to use

1. Clone/update the pipeline once on the Linux development VM. Requires Bash, Git with absolute common-directory support, flock, Python 3, current Claude Code and gh. Login to the intended subscription using `claude auth login`, and to GitHub using `gh auth login` if needed. Inspect `claude auth status --text` and account settings; do not enable paid overage. Never paste tokens into agent prompts. Approve only the intended repository and narrowly scoped legitimate commands in the trusted application; use `/permissions` in an interactive Claude session for configuration. A blanket permission bypass is not needed or authorized. dontAsk will deny operations outside existing permissions.
2. From the intended application checkout, run `~/projects/aws-dev-pipeline/bin/appdev check`. It must report PREFLIGHT_OK; this confirms basic access, not an actual model inference, board write, CI or merge. Verify existing board with `gh project list --owner OWNER` and `gh project field-list NUMBER --owner OWNER`. For an OAuth token missing project scope, the owner can authorize `gh auth refresh -s project` once if appropriate. Verify existing main policies and checks; stop if they are unknown. Review automatic deployment implications before allowing merges.
3. Pilot in an authorized disposable repository with real CI, a board, two small independent issues and a blocked dependent issue. Use `tmux new -s app-dev-pilot`, then `~/projects/aws-dev-pipeline/bin/appdev start 2` in that checkout. Monitor stream output or attach tmux. Confirm actual worker model/worktree/branch, tests and PR/check links. Test stop from a second shell in the same checkout: `~/projects/aws-dev-pipeline/bin/appdev stop`. Check with `status` and require terminal evidence; marker is cooperative, not hard enforcement. Confirm no new backlog claims, safe completion/checkpoint, verified main, no uncontrolled writers and correct GitHub status. Exercise blocked CI and restart reconciliation. Do not start overlapping controllers from different clones/hosts.
4. Once the live pilot passes, start a real project with `appdev start 3`; increase only based on measured resources, review capacity, quota and CI minutes. Use separate worktrees and the existing remote CI for heavy suites. Preserve branch protections. No production deployment unless separately authorized.

**Decision:** begin the pilot now; do not add more infrastructure first. The blockers to calling this fully production-ready are real authentication/permissions, actual end-to-end agent behavior, GitHub synchronization and merge verification, and graceful drain evidence. The system can be interrupted by model limits/errors; there is no guarantee of unattended recovery or correct model compliance. Fix concrete failures observed in the pilot before scaling. See the [master prompt](../AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md), [native GitHub contract](DEVELOPMENT_AND_MERGE_WORKFLOW.md#native-github-integration-contract) and [staged testing](ENTERPRISE_STAGED_TESTING.md).

## Final recheck — 2026-11-29 (Europe/Rome)

Re-inspected main at `9d23d78c316fa6cd50f89067a4538e9dfa87b88b`. The committed executable launcher and test file matched the local test copies by Git blob hash (`d8b838e5379f6a438a6804f0cb385b267c877da2` and `58c44b5e8c2cd965e9e0cf05dd964ba3806f20e3`). Re-ran Bash syntax checks and the entire offline suite on Linux with Bash 5.2.37, Git 2.47.3, flock 2.41.5 and Python 3.13.5. All five reported test groups passed; exit code 0. No Claude Code or GitHub CLI executable was installed in this test environment; both were simulated. No live application, CI, board, permissions or model inference was exercised.

Re-verified the official [goal documentation](https://code.claude.com/docs/en/goal#run-non-interactively), [CLI flags](https://code.claude.com/docs/en/cli-reference), [environment variables](https://code.claude.com/docs/en/env-vars), [permission modes](https://code.claude.com/docs/en/permission-modes), and [GitHub repo view fields](https://cli.github.com/manual/gh_repo_view). The launch syntax and native model/concurrency controls remain documented. The preflight's subscription JSON fields and installed CLI compatibility still require an actual machine check. The native goal evaluator relies on transcript evidence, not independent CI verification, and can exit or pause after a blocker; drain is cooperative. `dontAsk` denies actions that would otherwise prompt, so configure narrow permissions and verify them in the pilot. Review whether merging into main triggers an automatic production deployment before any write-enabled live run; use a disposable target without that side effect for initial validation.

Final decision unchanged: GO for a controlled live pilot after `appdev check` succeeds; NO-GO for unattended production-scale operation until live acceptance gates pass. No launcher, master prompt, target repository, VM, permissions or billing changes were made in this recheck. Keep the existing implementation stable; do not add more infrastructure before observing a concrete failure.

## Initial live pilot — lessons and current status

The first controlled live pilot used an authorized application with existing CI and mandatory human review. It demonstrated startup and local controller locking, but exposed important gaps:

- A held draft PR was created before the target's required human review; a draft is not an exception to that rule.
- Multiple heavyweight local test suites overlapped despite the intended one-heavy-suite policy.
- A cooperative drain marker was recorded, but the terminal session exited zero with interrupted tasks and uncommitted worker changes. This did not demonstrate graceful completion. No data loss was established.
- The initial run predated the event monitor, so later status output could not reconstruct its missing telemetry. Observed worktree count is not actual simultaneous worker count.

The subsequent implementation in [6b7fdd8](https://github.com/MSKazemi/aws-dev-pipeline/commit/6b7fdd82885e05aa65fbe41446633837ca22fc33) added shared test admission, session-scoped command hooks, explicit acknowledgement/checkpoints, foreground-only supported paths, bounded known CI watches, conservative terminal outcome and local publication hold by default. Previous exact-source offline verification reported ten launcher regression groups and three guard tests passing. See [issue #1](https://github.com/MSKazemi/aws-dev-pipeline/issues/1). This does not constitute a real Claude/GitHub acceptance test or guarantee preservation of all data.

For the next disposable-target pilot, verify actual hook events, model assignment, concurrency, publication hold, test serialization, drain acknowledgement, no new claims, preserved changes, correct terminal evidence, and restart reconciliation. Keep raw logs private and retain existing target approval gates.

**Current decision:** controlled alpha testing only. No production certification. The current master prompt and README take precedence over historical recommendations. Earlier detailed pilot records remain in Git history; do not infer confidentiality clearance from this summary.

## Live acceptance procedure (issue #1)

Run only on an explicitly authorized disposable GitHub repository with main, a real CI workflow, no production deployment or paid side effects, two small independent issues and a dependent third issue. Configure least-privilege Claude tool permissions and subscription/auth settings; never weaken target approval rules. Do not reuse a dirty or active real application as the test target.

1. Update AppDev to the intended main commit; record the commit, target SHA, installed CLI version and preflight result. Run offline verification first.
2. In the disposable target, invoke `appdev check`, then `appdev start 2` (default local mode). In another terminal inspect `appdev status` and the private readable log. Observe the actual SessionStart hook, requested and reported models, and overlapping worker activity rather than counting worktrees. Record the initial issue/PR and main state.
3. Exercise two targeted test requests via the shared wrapper. Confirm serialization and release after a failed command. Confirm that no unapproved push, PR or board mutation occurs. A local-only pilot does not establish real write-mode behavior.
4. While work is active, issue `appdev stop`. Verify acknowledgement, no new dispatch/claims, completion or a safe checkpoint of already admitted work, and preservation of dirty changes. Compare worktree refs and contents as appropriate; status metadata alone is not a backup.
5. Where a real CI run is already pending on the authorized disposable target, verify that drain records it as pending instead of waiting indefinitely. Use read-only GitHub status. Never fabricate a green check or bypass human review.
6. Verify final exit and outcome. `CHECKPOINT_RECORDED` is local evidence only; `RECOVERY_REQUIRED` is a valid conservative result for an interrupted or unverified run. If needed, inspect `appdev recover`, confirm previous writers have stopped, and only then run `appdev start 2 --recover`. Verify reconciliation without duplicate claims or discarded changes. A second stop must also finish or report recovery required truthfully.
7. Record only redacted summaries, exact commits, observed events, before/after worktree evidence, test commands, pending CI state, actual blockers and final outcome in issue #1. Keep raw transcripts private. Do not close the issue until the live acceptance criteria are met.

The release checker and fake-CLI suites do not replace this pilot. No live CLI or target operation was performed as part of this release preparation.
