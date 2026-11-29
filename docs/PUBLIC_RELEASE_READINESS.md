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
