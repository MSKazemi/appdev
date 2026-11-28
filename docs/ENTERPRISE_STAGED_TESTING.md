# Enterprise staged testing and integration

Status: default engineering policy for the enterprise prompt; target-specific test/CI configuration and performance must be verified. No CI policy was changed in any application.

## Principle

Enterprise quality does not require the entire regression suite after every code edit. It requires the right feedback at each development checkpoint and authoritative quality gates before integration/release. Optimize verified throughput, not lines of code or the number of passing tests reported.

| Stage | Trigger | Typical checks | Execution |
| --- | --- | --- | --- |
| T0 | During a change | Single reproducer, syntax, narrow lint/type checks | Worker worktree |
| T1 | Coherent task checkpoint | Affected unit suite, relevant regressions and fast build/static checks | Development host, bounded CPU/RAM |
| T2 | Coherent PR head | Required CI, impacted components/reverse dependencies, contracts, relevant integration/security | Existing CI runners |
| T3 | Merge candidate | All mandatory checks and risk-based broader/full regression on current integration state | Existing CI; queue or serialized candidate |
| T4 | Merged main | Main required CI, smoke and relevant integration | CI; freeze ordinary merges if red |
| T5 | Scheduled/release/high risk | Full regression, broad E2E, compatibility, performance, fuzz and security as required | Approved CI capacity |

The target's existing policies take precedence. If full regression is currently required on every PR, run it remotely and optimize execution without changing the requirement. Nightly tests never justify bypassing a merge gate. T3 may reuse identical, valid T2 evidence only where repository policy recognizes that exact head/integration candidate and environment.

## Test impact selection

Use the existing test dependency graph, build system or documented deterministic module-to-suite mapping. Identify changed code and transitive consumers, not only file names. Include regression tests and contract consumers for interface changes. Expand validation for shared libraries, auth/crypto, migrations, dependency/lockfile and build/CI/config changes; use broad/full required validation when impact is unknown. A docs-only path classification must reflect actual behavior and policy.

Treat any new affected-test selection as a pilot. Compare it to comprehensive runs for missed failures; do not automatically narrow repository-required checks. Keep traceability from each PR to selected suites, rationale, risk, exact head/base/integration SHA, command, status, counts, skips and artifact links. An AI selection is not evidence that omitted tests are safe.

## Optimize execution, not correctness

- Prefer one heavy local test process initially. Let independent coding tasks proceed while CI handles expensive test jobs. Limit concurrent jobs based on actual memory, CPU, runner quota and budget.
- Use native test sharding or GitHub Actions matrix jobs. Balance by measured duration where available, cap max-parallel, and use an aggregate required check that fails for missing/failed/cancelled required shards.
- Cache package dependencies and reusable build intermediates with keys including relevant toolchain and input/lockfile hashes. Never cache secrets; respect trust boundaries and prevent cache poisoning. Keep test results tied to exact source/build artifact, environment, suite/config and inputs; do not carry green status across an unverified SHA.
- Build once and share verified artifacts between compatible CI stages when appropriate. Keep full logs/artifacts under approved access, pass only concise relevant failures to agents.
- Use fail-fast for early feedback where acceptable. A canceled shard does not pass. Cancel superseded PR runs only within the same PR; do not cancel another PR, the main branch or required merge-group checks. A required workflow that is path-skipped can remain pending; keep the required aggregate gate running and explicitly verify each applicable check.
- Avoid launching full suites repeatedly from separate developer, QA and review agents. Rerun affected checks after edits; reuse valid evidence only at the same tested commit/environment.
- Prefer small, independent PRs and stable integration contracts. Never combine unrelated risky changes just to reduce CI executions.

Illustrative sizing only: a 5,000-test repository might run 20 targeted tests during a fix, 150 at the task checkpoint, 1,000 affected tests in PR CI, and all 5,000 at the appropriate comprehensive gate. Actual counts and runtimes must be measured, not assumed. Sharding reduces wall-clock time when runner resources and test independence allow; total compute usage can remain similar or rise.

## Merge strategy

Use an existing native GitHub merge queue where available and authorized. It checks combinations against the latest target branch and earlier queue entries; required GitHub Actions workflows need merge_group in addition to pull_request triggers. Availability depends on repository ownership/plan (organization public repositories and private organizations on Enterprise Cloud). Do not assume it is available for a personal private repository. Otherwise use a single integration authority, current-base candidate checks and existing protections; no direct concurrent main writes, no stale evidence, no admin bypass. When main changes during validation, revalidate as required. Keep post-merge checks and recovery.

## Acceptance and measurement

Record median and p95 local feedback, CI wall time, queue delay, test-run minutes, review rework, verified merges/hour, escaped regressions, flaky tests and subscription usage if available. Compare against a baseline for similar changes. Investigate flakes rather than blindly retrying until green. Measure two or three complete issues and a multi-PR integration run before increasing concurrency. Test a drain with active work and waiting CI in a disposable authorized target. Do not claim enterprise readiness until real code, CI and recovery behavior are demonstrated.

References reviewed 2026-11-28:
- [Deployment pipeline](https://martinfowler.com/bliki/DeploymentPipeline.html)
- [Harness engineering for coding agents](https://www.martinfowler.com/articles/harness-engineering.html)
- [GitHub merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)
- [GitHub workflow events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows)
- [GitHub workflow matrix](https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations)
- [GitHub workflow concurrency](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/control-workflow-concurrency)
- [GitHub dependency caching](https://docs.github.com/en/actions/concepts/workflows-and-actions/dependency-caching)
- [GitHub workflow artifacts](https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts)
- [Required status check troubleshooting](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/collaborating-on-repositories-with-code-quality-features/troubleshooting-required-status-checks)
