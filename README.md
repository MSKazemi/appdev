# AWS Autonomous Development Pipeline

A reusable Brain-led Claude Code engineering workflow for software projects with existing GitHub issues, epics, milestones and PRs. The default model policy is Haiku-first with a Sonnet Brain and independent Sonnet code review; deterministic operations do not require an LLM. Main is the permanent integration branch.

## Start here

| File | Purpose |
| --- | --- |
| [AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) | Canonical complete prompt to give Claude Code in the target application repository. |
| [Agent team architecture](docs/AGENT_TEAM_ARCHITECTURE.md) | Roles, delegation, work ownership, communication and dynamic scheduling. |
| [Cost-aware model routing](docs/COST_AWARE_MODEL_ROUTING.md) | Haiku-first routing, Sonnet review, escalation and subscription-aware efficiency. |
| [Claude Code capability and efficiency audit](docs/CLAUDE_CODE_CAPABILITY_AND_EFFICIENCY_AUDIT.md) | Official-docs review: native supervisor, goals, workflows, economy profile and prioritized implementation backlog. |
| [Development and merge workflow](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Issue-to-PR state machine, quality gates, merge policy and GitHub reconciliation. |
| [AWS setup and continuous operation](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Interactive startup, persistent supervisor design, recovery and operational safeguards. |

## Quick start: use with any existing application

Keep the pipeline checkout outside application repositories so that one copy can be reused. Example layout: `~/projects/aws-dev-pipeline` alongside `~/projects/my-app`. The target application's own CLAUDE.md, code, GitHub issues, epics and policies remain authoritative.

### Install or update the shared pipeline

```bash
mkdir -p ~/projects
git clone https://github.com/MSKazemi/aws-dev-pipeline.git ~/projects/aws-dev-pipeline
# If already cloned, update instead:
git -C ~/projects/aws-dev-pipeline pull --ff-only origin main
```

### Launch the Brain from an application

The example below enables full teams. For a proposed lower-usage subagent-first profile and its isolation caveats, see the [capability and efficiency audit](docs/CLAUDE_CODE_CAPABILITY_AND_EFFICIENCY_AUDIT.md#5-proposed-economy-launch-profile). The economy profile is not yet benchmarked or installed.

```bash
cd ~/projects/my-app
claude --version
gh auth status
git remote -v
git status --short
export CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
claude --model sonnet "$(cat "$HOME/projects/aws-dev-pipeline/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md")"
```

Run the launch command from the intended application's checkout, not from the pipeline checkout. Review the initial workspace trust and scoped permissions as appropriate; verify that GitHub credentials can access the target repository and, if needed, its existing Projects V2 board. Do not copy tokens into prompts. The Brain is instructed to discover the actual target checkout, reconcile existing work, start the team and execute ready tasks. The interactive CLI initial-prompt syntax avoids manually pasting the master prompt. Do not use `-p` for interactive agent teams.

### Optional: one-command launcher for Bash or Zsh

Add this function to your shell configuration (for example `~/.bashrc` or `~/.zshrc`):

```bash
appdev() {
  local root prompt
  root="$(git rev-parse --show-toplevel)" || return 1
  prompt="$HOME/projects/aws-dev-pipeline/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"
  if [ ! -s "$prompt" ]; then
    printf '%s\n' "Master prompt missing: $prompt" >&2
    return 1
  fi
  (
    cd "$root" || exit 1
    export CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=1
    claude --model sonnet "$(cat "$prompt")"
  )
}
```

After reloading your shell configuration, run `appdev` from the intended application checkout. This helper is a documented shell example, not an installed or tested service.

### Run on an AWS VM

If tmux is installed, use `tmux new -s app-dev` before launching the team. Detach with Ctrl+B then D, and reconnect with `tmux attach -t app-dev`. This preserves a terminal session during SSH disconnects while the VM and processes remain alive. It does not restart crashed processes or guarantee resumption of agent teams. Do not start a second Brain against the same target without reconciling active workers, worktrees and PRs.

For the initial configuration, keep the Brain on Sonnet and start up to two Haiku developers for low-risk tasks, one Haiku QA worker and one Sonnet reviewer as needed. Use Sonnet for complex development and design. Prefer short-lived subagents to full teams when tasks are self-contained; execute deterministic operations directly. See [cost-aware model routing](docs/COST_AWARE_MODEL_ROUTING.md). No routine human confirmations are needed within authorized scope, but required repository checks and approvals are not bypassed. Use scoped permissions, not unrestricted permission bypass; interactive permission prompts may still occur. Monitor the first run, verify the agents and test/merge gates, and use a disposable authorized target for recovery experiments. See [AWS setup and continuous operation](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) for the proposed persistent supervisor.

Official Claude Code references: [CLI reference](https://code.claude.com/docs/en/cli-reference), [Agent teams](https://code.claude.com/docs/en/agent-teams), [Permissions](https://code.claude.com/docs/en/permissions).

## Current implementation status

This repository contains the operating prompt and design documentation. It does **not** yet contain a running supervisor, worker runtime, database implementation or deployed AWS infrastructure. A prompt does not guarantee uninterrupted execution. The next engineering milestone is a persistent supervisor with recoverable task state and validated merge gates.

The master prompt is authoritative for agent behavior; the guides explain its implementation. Keep them consistent. All changes to this prompt repository are made on `main`; no new branches were created for this documentation.

Last repository audit: 2026-11-28 (Europe/Rome). Prior to this documentation update, the root contained only the original prompt, no issues or PRs were returned, no workflow directory was found, and main was reported unprotected with no repository rulesets. Milestone and Projects V2 inventory were not verified.
