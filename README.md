# AWS Autonomous Development Pipeline

A simple reusable Claude Code development prompt for existing applications with GitHub issues, epics, milestones and PRs. Start with one Sonnet Brain, temporary Haiku workers, Sonnet review and the application's existing tests/CI. No custom orchestration infrastructure is required.

## Quick start

Keep one shared pipeline checkout alongside your application repositories. Clone it once using authorized GitHub credentials:

```bash
mkdir -p ~/projects
git clone https://github.com/MSKazemi/aws-dev-pipeline.git ~/projects/aws-dev-pipeline
```

If already cloned, update it:

```bash
git -C ~/projects/aws-dev-pipeline pull --ff-only origin main
```

From the **target application's root**, verify access:

```bash
cd ~/projects/my-app
claude --version
gh auth status
git remote -v
git status --short
```

Start the Brain:

```bash
CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=0 \
CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 \
claude --model sonnet "$(cat "$HOME/projects/aws-dev-pipeline/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md")"
```

The Brain reads the target's policies and backlog, uses Haiku for straightforward tasks, escalates complex work to Sonnet, and verifies changes before policy-compliant merges into main. Start with one implementation worker; allow two independent workers after a successful end-to-end cycle. If a separate worker is unnecessary, do not spawn one. Existing repository-required reviews, tests and permission boundaries remain mandatory. Check effective settings if experimental teams or advisors are enabled by other configuration.

Optional: run inside `tmux new -s app-dev` on an existing AWS VM. Detach with Ctrl+B then D, reconnect with `tmux attach -t app-dev`. A tmux session survives SSH disconnection while the VM/processes remain alive; it is not automatic crash recovery.

### Optional shell shortcut

Add to your Bash or Zsh configuration:

```bash
appdev() {
  local root prompt
  root="$(git rev-parse --show-toplevel)" || return 1
  prompt="$HOME/projects/aws-dev-pipeline/AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md"
  [ -s "$prompt" ] || { printf '%s\n' "Missing prompt: $prompt" >&2; return 1; }
  (
    cd "$root" || exit 1
    CLAUDE_CODE_EXPERIMENTAL_AGENT_TEAMS=0 \
    CLAUDE_CODE_DISABLE_ADVISOR_TOOL=1 \
    claude --model sonnet "$(cat "$prompt")"
  )
}
```

Reload the shell configuration, then run `appdev` inside the intended app checkout. If you installed the earlier team-enabled shortcut, replace it with this version. No existing local shell configuration is modified by this repository update.

## Working-first acceptance

Before adding more automation, demonstrate one real issue -> implementation -> tests -> independent review -> eligible PR merge -> verified main cycle. Then run a second issue without routine human direction. Check actual model routing, permissions, test/merge evidence and resource usage. If failures occur, fix that concrete problem instead of adding infrastructure preemptively. Mandatory approvals and missing permissions may still block individual tasks.

## Documentation

The [master prompt](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) is the default operating specification. The following references are optional; they do not have to be installed or implemented to start.

| File | Purpose |
| --- | --- |
| [Agent team architecture](docs/AGENT_TEAM_ARCHITECTURE.md) | Extended roles and optional parallel team architecture. |
| [Development and merge workflow](docs/DEVELOPMENT_AND_MERGE_WORKFLOW.md) | Testing, review and integration quality gates. |
| [Cost-aware model routing](docs/COST_AWARE_MODEL_ROUTING.md) | Detailed model choices and optional advisor experiments. |
| [AWS setup and continuous operation](docs/AWS_SETUP_AND_CONTINUOUS_OPERATION.md) | Future persistent supervisor and recovery research. |
| [Claude Code capability and efficiency audit](docs/CLAUDE_CODE_CAPABILITY_AND_EFFICIENCY_AUDIT.md) | Advanced native capabilities, benchmarks and potential future work. |

Defer custom SQLite scheduling, daemon integration, plugins, hooks, dynamic workflows, cloud automation and advisors until real usage demonstrates the need. Full agent teams are optional, not the normal launch path.

## Status

Documentation and prompt only. The launcher and agent behavior have not been tested on the owner's AWS VM. Continuous operation depends on the session, subscription quota, authentication and target permissions. No new infrastructure, installed service, billing or branch protections have been changed. Keep changes to this shared repository on main. The advanced research is preserved for future use, but the simple master prompt takes precedence for initial development.

Official references: [Claude Code CLI](https://code.claude.com/docs/en/cli-reference), [subagents](https://code.claude.com/docs/en/sub-agents), [environment variables](https://code.claude.com/docs/en/env-vars), [permissions](https://code.claude.com/docs/en/permissions).
