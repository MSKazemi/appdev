# Contributing to AppDev

Thanks for helping improve this experimental launcher. Start with the [README](README.md), [master prompt](AUTONOMOUS_DEVELOPMENT_MASTER_PROMPT.md) and [security policy](SECURITY.md). Use GitHub Issues to propose a focused change and check for existing work before opening another issue.

## Development

Use Linux with Bash, modern Git, Python 3 and util-linux flock. Offline tests substitute fake Claude and GitHub CLIs; no subscription, tokens, real agent execution, cloud infrastructure or target-repository access is necessary.

```bash
bash -n bin/appdev
bash -n tests/test_appdev.sh
python3 -m py_compile bin/appdev_guard.py bin/appdev_monitor.py tests/test_appdev_guard.py
bash tests/test_appdev.sh
python3 tests/test_appdev_guard.py
```

Keep dependencies minimal, preserve target approval rules and private runtime data, and avoid broad rewrites without evidence. Add regression tests for changes to admission, locking, publication, monitor, recovery and exit semantics. Separate simulated tests from real provider/CI observations. For a live test, use a disposable authorized target and do not publish or spend money without the applicable approval.

## Pull requests

Use a focused PR from your fork, referencing the existing issue where applicable. Explain what changed, the problem it solves, the tests actually executed and any limitations. Report exact test failures and unverified assumptions; do not claim fake CLI tests validate autonomous orchestration. Do not attach raw model logs or credentials. Human review and relevant CI checks are required before integration.

By contributing to a publicly licensed release, you must have the right to submit your contribution under its license. Do not submit confidential third-party code or prompts. Report security issues privately as described in SECURITY.md.
