# Final readiness review and first live pilot

**Review date:** 2026-11-28 (Europe/Rome). **Scope:** private MSKazemi/aws-dev-pipeline on main, pre-review commit `9a5cb07b7af33adaeea733ab9d302ef333299078`. **Decision: ready for a controlled live pilot; not yet production-certified.** This does not claim that a Claude team has run on the owner's AWS VM.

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

## YazSes local pilot — target-specific check (2026-11-29)

Read-only review of the public MSKazemi/yazses repository at main commit `66a03805fff846df100c36628db41936ba0eb894`. GitHub reports main protected and active rulesets for no force-push/delete and immutable release tags. Detailed branch protection was inaccessible (HTTP 403); do not infer required checks/reviews from this. Open issues and epics exist, no open PRs were returned in the inspected response. The repository has an existing Python/uv development environment, `AGENTS.md` imported by `CLAUDE.md`, `.github/CI_POLICY.md`, and `REVIEWING.md`. The latter two define existing CI and review gates. `.github/workflows/test.yml` implements fast/full lanes, an aggregate `ci-gate`, cancellation of obsolete PR runs and CI parallelism. Fast-lane PRs still execute the full Linux baseline; do not weaken that policy. Project status workflow identifies owner MSKazemi, project number 8; actual live board access and fields remain unverified. Respect its existing assignment-driven synchronization.

Important target constraints: AGENTS.md requires the human author to read a PR before it is opened, truthful human verification disclosure, no AI authorship trailers, no private audio/transcripts/voiceprints/corpus uploads, and no autonomous spending. REVIEWING.md requires appropriate human judgment and risk-lane approvals. The release/publish workflows are triggered by version tags or manual dispatch, and docs.yml can deploy the public Pages site on relevant main pushes. Therefore a fully autonomous write-enabled run against the public YazSes repository is not yet a safe first end-to-end test. Do not bypass these policies, modify release settings or claim human review. Keep all existing tests and protections. Run appdev check and the offline launcher suite first; use a local-only scoped Claude pilot for one low-risk task with synthetic data, targeted pytest, and lint, then have the maintainer read the diff before any PR is opened. Use a disposable authorized target without public deployment for the full unattended start/status/drain/merge test. Only use appdev start on YazSes when the current permissions, policy-required human gates, and public deployment implications are accounted for. The existing appdev launcher has no dedicated local-only or dry-run start flag. No target repository or local computer was modified; no live Claude run was performed.

For sibling checkouts, run `cd /path/to/repo/yazses` then `../aws-dev-pipeline/bin/appdev check`. The same relative path works for status/stop and a permitted start. Local path spelling is user-specific; verify with ls/pwd. References: [AGENTS.md](https://github.com/MSKazemi/yazses/blob/66a03805fff846df100c36628db41936ba0eb894/AGENTS.md), [CI policy](https://github.com/MSKazemi/yazses/blob/66a03805fff846df100c36628db41936ba0eb894/.github/CI_POLICY.md), [reviewing](https://github.com/MSKazemi/yazses/blob/66a03805fff846df100c36628db41936ba0eb894/REVIEWING.md), [project status](https://github.com/MSKazemi/yazses/blob/66a03805fff846df100c36628db41936ba0eb894/.github/workflows/project-status.yml), [docs deployment](https://github.com/MSKazemi/yazses/blob/66a03805fff846df100c36628db41936ba0eb894/.github/workflows/docs.yml).
