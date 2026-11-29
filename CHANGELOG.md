# Changelog

Notable changes to AppDev. The project is an experimental alpha and has no tagged releases yet.

## [Unreleased]

### Security
- The session guard now classifies nested shell scripts. `bash -c`, `sh -c`, `dash -c`, `zsh -c` and `ksh -c` payloads (including behind simple `env`/`timeout`/`nice` prefixes and inside `appdev test --`), and executable `$(...)` and backtick substitutions, are checked like top-level commands. Previously a publishing Git or GitHub command wrapped in `bash -c` or `sh -c` passed the local-mode publication hold. Commands it cannot classify are denied.
- The preflight refuses forks, renames and extra clones of AppDev as a target, detected by its prompt and guard files and by the installation's Git common directory, in addition to the canonical repository name.

### Performance
- The monitor throttles `progress.json` rewrites to about once per second. It still flushes immediately for init, task-state and result events, periodically during quiet periods, and once at end of stream. On a synthetic 36.6k-event, 300-agent stream, monitor CPU time fell from about 27.6 s to about 1.5 s, with identical final snapshot, activity log and raw event log.
- The guard hook reads `config.json` once per tool call instead of up to three times.

### Testing and CI
- Offline tests no longer inherit the developer's global or system Git configuration and hooks.
- The release checker syntax-checks every shell script and compiles every Python module and test.
- CI adds a static-analysis job: ShellCheck 0.11.0 (warnings and errors) and Ruff 0.17.6 (the correctness rules in `ruff.toml`), each pinned by checksum.
