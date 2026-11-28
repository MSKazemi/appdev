# AWS Autonomous Development Pipeline

A reusable Brain-led Claude Code engineering workflow for software projects with existing GitHub issues, epics, milestones and PRs. All agents use Sonnet. Main is the permanent integration branch.

## Start here

| File | Purpose |
| --- | --- |
| [AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) | Canonical complete prompt to give Claude Code in the target application repository. |
| [Agent team architecture](docs/AGENT_TEAM_ARCHITECTURE.md) | Roles, delegation, work ownership, communication and dynamic scheduling. |
| [Development and merge workflow](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Issue-to-PR state machine, quality gates, merge policy and GitHub reconciliation. |
| [AWS setup and continuous operation](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Interactive startup, persistent supervisor design, recovery and operational safeguards. |

## Quick start

Clone this private prompt repository using authorized GitHub credentials. From the root of your **target application checkout**, with an authenticated Claude Code installation:

```bash
export CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
claude --model sonnet
```

Paste the master prompt into the session (or give Claude its absolute local path). The Brain discovers the actual target checkout, reconciles existing work and starts the team. Do not run it in an unintended repository.

For the initial configuration, use two developers, one QA and one reviewer under the Brain. Delegate architecture, integration and project-management roles as workload requires. No routine human confirmations are needed within authorized scope, but required repository checks and approvals are not bypassed.

## Current implementation status

This repository contains the operating prompt and design documentation. It does **not** yet contain a running supervisor, worker runtime, database implementation or deployed AWS infrastructure. A prompt does not guarantee uninterrupted execution. The next engineering milestone is a persistent supervisor with recoverable task state and validated merge gates.

The master prompt is authoritative for agent behavior; the guides explain its implementation. Keep them consistent. All changes to this prompt repository are made on `main`; no new branches were created for this documentation.

Last repository audit: 2026-11-28 (Europe/Rome). Prior to this documentation update, the root contained only the original prompt, no issues or PRs were returned, no workflow directory was found, and main was reported unprotected with no repository rulesets. Milestone and Projects V2 inventory were not verified.
