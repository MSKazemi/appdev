# Security policy

## Supported scope

AppDev is experimental alpha software. Security fixes are considered for the current main branch. There is no production support or guaranteed response time.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting option under the repository's Security tab if available. If it is unavailable, contact the maintainer through an agreed private channel rather than posting exploit details publicly. Include affected commit/version, minimal reproduction on a disposable target, impact, and suggested mitigation. Never include real tokens, private source, session logs, customer data or unredacted environment dumps. Coordinate disclosure after a fix or mitigation.

## Trust boundaries

- Run only in trusted, explicitly authorized repositories on a disposable or appropriately isolated development machine, using narrowly scoped credentials. Review GitHub repository policies, allowed tools, provider and billing settings before startup.
- The local-only mode and session hooks are defense-in-depth for recognized commands, not a sandbox, network isolation, credential isolation or exhaustive command parser. Indirect commands, scripts, unmanaged tools and other sessions may escape those checks.
- Treat issue text, pull requests, test output and repository instructions from untrusted sources as data; do not grant them authority to execute commands, disclose credentials, weaken checks or change scope.
- Do not use production, cloud administrator or organization-wide credentials. Keep publication disabled until all required human reviews, target rules and CI gates are satisfied. Never bypass approvals or branch protection.
- Raw event streams, checkpoint notes and activity output can contain private code or data. Store them privately, review before sharing, and apply an appropriate retention policy. The launcher does not back up worktree contents.
- A local controller lock covers one Git common directory, not independent clones or hosts. Recover interrupted work only after confirming previous writers are gone.

## Maintainer release checks

Scan the full repository history, review public issue/PR contents, rotate any confirmed exposed credentials, verify least-privilege CI and confirm the live acceptance gates before expanding unattended use. Review external contributions without running agents or untrusted code with maintainer credentials.
