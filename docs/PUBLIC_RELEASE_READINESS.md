# Public release readiness — 2026-11-29

## Decision

**Recommended: public open-source alpha after a short release gate; not production-certified.** Keep visibility private until the owner explicitly approves release. The core is a portable Linux/GitHub/Claude Code workflow, not an AWS service or a security sandbox. The existing project is valuable as a small, cost-aware engineering supervisor with staged testing, independent review, worktree isolation, optional publication, activity monitoring and recoverable cooperative drain.

## Observed baseline

Reviewed main at [6b7fdd8](https://github.com/MSKazemi/aws-dev-pipeline/commit/6b7fdd82885e05aa65fbe41446633837ca22fc33), 2026-11-29 Europe/Rome. GitHub reported private visibility, one remote branch (main), 14 tracked files, 23 listed main commits, no PRs, no releases, zero workflow runs, no rulesets, and main not protected. The source tree has no LICENSE, SECURITY.md, CONTRIBUTING.md, .gitignore or workflow. Issue #1 remains open: implementation and simulated tests are recorded in its comments; live recovery/drain and actual worker behavior are not accepted yet. README and master prompt are canonical; older research docs are historical.

The current tree was reviewed for recognizable credential patterns and obvious project-specific context. No confirmed embedded live credential was established by this limited review; test fixtures contain deliberately fake credentials. This is not a full secret scan. Commit metadata and full history, tags/other refs, issue comments, screenshots/attachments, private operational details, and ownership/third-party IP have not been comprehensively cleared. Git history listing succeeded; an attempted patch audit did not complete within connector limits. No tests were rerun in this review.

## Release gates

| Priority | Gate | Acceptance evidence |
| --- | --- | --- |
| P0 if actual secret/confidential IP found; otherwise P1 | Confidentiality and ownership | Scan all local Git refs/history using a maintained secret scanner; inspect results privately, review commit metadata, issues/comments/attachments, and any target/customer-specific references. Rotate confirmed secrets before history cleanup; obtain owner approval for any destructive history rewrite. Confirm rights to release all code, prompts, examples and documentation; no third-party confidential material. Remove or generalize target-specific pilot details, including from earlier history if they are not intended for publication. Do not copy raw events, transcripts, machine paths or credentials into the audit. |
| P1 | License and scope | Owner chooses license; Apache-2.0 proposed (explicit patent grant), MIT alternative. Confirm copyright attribution and any third-party notices. Do not add a license without owner's choice and ownership review. |
| P1 | Security boundary | Document trusted target checkouts only, least privilege, local mode is not credential isolation, no production/admin credentials, no untrusted PR/issue content execution without review, and known hook/indirect-command limitations. Add SECURITY.md, appropriate .gitignore and public-safe contribution guidance. Recommend disposable isolated test host and human approval for publication. |
| P1 | Repeatable verification | Add minimal GitHub Actions CI for Bash syntax, Python compile, the shell suite and guard suite. Read-only default workflow token; do not run agents, real credentials or paid services in CI. Protect main against force-push/delete and require passing checks as appropriate. Re-run tests against release commit; do not treat fake CLI tests as real orchestration evidence. |
| P1 | Live alpha acceptance | Complete a disposable-target recovery pilot under issue #1: verify real hook firing, observed model assignment and concurrency, local-mode publication hold, shared test admission, stop acknowledgement, no new claims, preserved changes, final checkpoint or explicit recovery-needed state, and resume/reconciliation. No real project publication without existing approvals. |
| P2 | Public positioning | Lead with appdev as a lightweight autonomous development launcher for Linux (AWS optional). Add concise demo and supported version requirements, known limitations, example target repo, experimental label and first v0.1.0-alpha release. Avoid claiming production certification, unlimited subscription capacity or guaranteed cost savings. Confirm upstream service terms and current supported CLI behavior. |

Do not create a new branch for the audit. No visibility, license, CI, branch rule, target application, credentials, billing, or history changes were made. Owner must decide whether to retain historical pilot details publicly, approve licensing, and authorize release after evidence. No external publication is authorized by this report.

## References

- [Current README](../README.md)
- [Existing readiness report](FINAL_READINESS_REVIEW.md)
- [Existing live acceptance issue #1](https://github.com/MSKazemi/aws-dev-pipeline/issues/1)
- [GitHub visibility consequences](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/managing-repository-settings/setting-repository-visibility)
- [GitHub sensitive history removal](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/removing-sensitive-data-from-a-repository)

## Public alpha preparation — 2026-11-29

Owner requested public preparation. The proposed public name in README is AppDev; the repository URL remains unchanged. Apache-2.0 is prepared as the previously recommended license; final authority to distribute all material remains an owner decision. No copyright ownership or upstream commercial service entitlement was inferred.

The 24 commits reachable through the listed main history at baseline 470c098 were checked via connector-returned textual patches, in three batches. No missing changed-file patches were reported. The credential-pattern check (AWS key prefixes, common GitHub/Anthropic/Slack token prefixes, private-key delimiters, and user/password URL patterns) found one deliberately fake URL in an offline test fixture. No confirmed live credential or matches for the selected private-project terms were identified. This is a limited heuristic review, not a maintained secret scanner or a comprehensive manual confidentiality audit. Commit metadata may include non-noreply author identities; verify acceptable disclosure. Tag enumeration was unavailable/returned no refs via the attempted endpoint; local refs, unreachable objects, GitHub attachments, and nonstandard secrets have not been comprehensively checked.

The README and current readiness notes generalize target-specific live pilot details, preserving the engineering lessons. Existing commit history and issue #1 still contain historical pilot context. No history rewrite is authorized. The owner should review that context and commit metadata, confirm licensing rights, and run a maintained local full-history secret scan before making the repository public. If a sensitive item is found, rotate credentials as applicable and agree on history/issue remediation before changing visibility.

This preparation adds a public-facing README, standard Apache-2.0 license text, contribution and security policies, ignore rules and a PR template. CI is a separate release-preparation change and requires verification. The repository is still private; live acceptance remains open in issue #1. No release tag or external publication is claimed.

## Release blocker follow-up — 2026-11-29

GitHub run [46206890329](https://github.com/MSKazemi/aws-dev-pipeline/actions/runs/46206890329) on commit a48dc9d failed twice. Both jobs have empty runner names and zero recorded steps; the second job has runner_id 0. No regression execution was observed. The first job's log download returned BlobNotFound, and the check-run annotation endpoint is unavailable to the connected tool. GitHub reports an annotation; inspect it in the UI or with an authenticated owner CLI. Root cause remains unverified (possible account, Actions policy or scheduling problem). A retry was requested once; do not keep retrying or change runtime code to hide this infrastructure failure.

Owner diagnostic:

```bash
gh api repos/MSKazemi/aws-dev-pipeline/check-runs/141173302018/annotations --jq '.[] | {annotation_level,title,message}'
```

If GitHub reports an account payment or spending-limit issue, resolve it in account billing without committing to new spending automatically. If it reports policy restrictions, review Actions settings. After the specific cause is resolved, rerun the latest offline workflow and verify actual test execution.

A local release checker now shares the offline verification commands with CI. The new checker and fixture suite were executed in an isolated Linux test directory: three fixture groups passed (both scan modes and redaction, fail-closed scan/test failures, clean main/matching fetched remote and shallow-clone rejection). These fixtures use a fake scanner and stub runtime tests; they validate checker control flow, not actual secret detection or live agent behavior. Tested script blob hashes: c7b5528fc74c5070354755583cee7447ffefec33 and 441f1563b722f3fbbc9bdfc3319fe6f7ad4ea809.

Run this on the owner's trusted, full authenticated clone after installing a current trusted [Gitleaks CLI](https://github.com/gitleaks/gitleaks):

```bash
git fetch --prune --tags origin '+refs/heads/*:refs/remotes/origin/*'
git pull --ff-only origin main
bash tests/test_release_check.sh
bash scripts/check-release.sh --release
```

The release check rejects shallow/dirty/different-branch/diverged checkouts, uses explicit built-in Gitleaks rules without repository suppression comments or local ignores, redacts output, scans all locally available refs with merge diffs plus an exported committed tree, then executes the existing offline suites. No raw report is written. Review results privately; a scanner exit failure or any candidate blocks the check. No real Gitleaks binary or authenticated clone was available in the execution environment, so a real full-history scan remains pending. Even a clean scan cannot establish absence of confidential IP or clear commit metadata, issue discussions, attachments, remote-only refs or hidden objects. The GitHub repository UI showed one branch and zero tags. Confirm all remaining ownership and disclosure gates in issue #2. No branch protection, visibility, live target, history, billing or credentials have been changed.

## Independent offline re-verification — 2026-11-29

Baseline: main commit [3e0f149](https://github.com/MSKazemi/aws-dev-pipeline/commit/3e0f14949e66ad262f68cee24fa9e29d3710da36). Seven executable/source/test files were reconstructed from GitHub in an isolated Linux checkout and individually checked with git hash-object against the exact repository blobs:

| File | Verified blob |
| --- | --- |
| bin/appdev | f5efb602055fff748ddaba99bab6b10809d2f761 |
| bin/appdev_guard.py | 954df85705c687fa297fb9994a6e686d8385ce52 |
| bin/appdev_monitor.py | 73142fe704d22ba7fa4296b66c8cd950b6ef7bec |
| scripts/check-release.sh | c7b5528fc74c5070354755583cee7447ffefec33 |
| tests/test_appdev.sh | 5070c105567a1cef9799e8e1b53881b7b0d34d4d |
| tests/test_appdev_guard.py | 096fbe94344857ae8f09eb062db6d4f287375bc7 |
| tests/test_release_check.sh | 441f1563b722f3fbbc9bdfc3319fe6f7ad4ea809 |

Environment: Linux, Bash 5.2.37, Git 2.47.3, Python 3.13.5, util-linux flock 2.41.5. The first combined run exceeded its environment time limit after five passing launcher groups; Python startup was measured at approximately 0.64 seconds per invocation. A standard-library virtual environment (no packages installed) reduced startup to approximately 0.01 seconds. The unchanged combined suite then exited zero: **10 launcher groups, 3 guard unit tests, 3 release-checker fixture groups all passed**. Executed commands: bash scripts/check-release.sh --offline; bash tests/test_release_check.sh. Bash syntax and Python compilation also passed. All seven code/test files match GitHub exactly; the nonempty master-prompt fixture was a placeholder because the fake CLI checks invocation rather than executing the prompt. The offline output identifies a synthetic reconstruction commit, not the original remote commit. This is not a full clone, full-history Gitleaks scan, or real Claude/GitHub/CI acceptance test.

Latest GitHub Actions run [46207680761](https://github.com/MSKazemi/aws-dev-pipeline/actions/runs/46207680761) independently rechecked: failure, runner ID 0, no steps. Local offline evidence does not establish a green GitHub workflow. The exact account/runner error annotation remains inaccessible through the connector. Do not retry repeatedly or modify working code to mask this.

Privacy follow-up: the 27 listed main commits contain two distinct author/committer email values, one of which is not a GitHub noreply address. Review acceptability privately before visibility change; no email addresses are reproduced here. Issue comments contain historical pilot context; no GitHub user-attachment links were found in the returned issue comments. This is not comprehensive disclosure clearance. Owner must confirm licensing and disclosure rights, run the real maintained full-history scanner on a trusted authenticated clone, and complete issue #1 live acceptance. No branch protection, visibility, billing, history, target repository or runtime code changed during this verification.
