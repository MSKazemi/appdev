#!/usr/bin/env python3
"""Read-only local HTML overview of one AppDev run; observations, not proof."""
import datetime as dt
import fcntl
import html
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from appdev_agents import TERMINAL, age, lifecycle, load, view_state
from appdev_routing import comparison, distribution

LIVE = {"STARTING", "RUNNING", "DRAIN_REQUESTED", "FINALIZING"}
REFRESH_SECONDS = 15
LIMIT = 1000
QUIET_SECONDS = 600
UNKNOWN_RETRIES = 5
ORIGIN = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)")
GITHUB_SECONDS = 60
ACTIVITY = re.compile(r"\[\d\d:\d\d:\d\d\] \[(AGENT REQUEST|TASK|TOOL ERROR|ROUTING WARN)\] ")
STYLE = """
:root{color-scheme:light dark}
body{font:14px/1.5 system-ui,sans-serif;max-width:1000px;margin:24px auto;padding:0 16px}
h1{font-size:20px;margin:0}h2{font-size:15px;margin:24px 0 6px}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:4px 8px;border-bottom:1px solid #8884;vertical-align:top}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#8881;padding:10px;font-size:12px}
.tiles{display:flex;flex-wrap:wrap;gap:8px}.tile{background:#8881;padding:8px 14px;min-width:90px}
.tile strong{display:block;font-size:22px}
.muted{opacity:.7}.yes{color:#1a8a4a;font-weight:600}.no{opacity:.6}.bad{color:#c0392b;font-weight:600}
"""


def esc(value, limit=300):
    text = "" if value is None else str(value)
    return html.escape("".join(c if c.isprintable() else " " for c in text[:limit]), quote=True)


def obj(value):
    return value if isinstance(value, dict) else {}


def origin_repository(root):
    """The GitHub repository behind origin, matching the launcher's accepted URL forms."""
    urls = (command(root, "git", "remote", "get-url", "--all", "origin") or "").splitlines()
    if len(urls) != 1:
        return None
    match = ORIGIN.fullmatch(urls[0].rstrip("/").removesuffix(".git"))
    return "github.com/" + match.group(1) if match else None


def command(root, *argv):
    """Run a read-only command; None means unavailable, never an empty result."""
    env = dict(os.environ, GH_PROMPT_DISABLED="1")
    if argv[0] == "gh":
        # gh may otherwise prefer an upstream remote over the origin AppDev works on.
        name = origin_repository(root)
        if name is None:
            return None
        env["GH_REPO"] = name
    try:
        done = subprocess.run(argv, cwd=root, capture_output=True, timeout=15, env=env)
    except (OSError, subprocess.SubprocessError):
        return None
    # No newline translation: a carriage return inside a subject is not a new record.
    return done.stdout.decode("utf-8", "replace") if done.returncode == 0 else None


def branches(root):
    """Local branches holding commits that origin/main does not contain."""
    refs = command(root, "git", "for-each-ref", "--sort=-committerdate",
                   "--format=%(refname:short)%00%(objectname)%00%(committerdate:short)", "refs/heads")
    if refs is None or command(root, "git", "rev-parse", "--verify", "-q", "origin/main") is None:
        return None
    rows = []
    for line in [x for x in refs.split("\n") if x][:100]:
        name, sha, date = line.split("\0")
        ahead = (command(root, "git", "rev-list", "--count", f"origin/main..{sha}") or "").strip()
        if ahead in {"", "0"}:
            continue
        remote = (command(root, "git", "rev-parse", "--verify", "-q", f"refs/remotes/origin/{name}") or "").strip()
        where = "pushed" if remote == sha else "pushed, differs from local" if remote else "local only"
        rows.append({"name": name, "head": sha[:8], "ahead": ahead, "date": date, "where": where})
    return rows


def mentions(text, number):
    """A branch-name number token; dates, versions and hashes do not count."""
    text = re.sub(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "-", text or "")
    return bool(re.search(rf"(?<![0-9A-Za-z.]){number}(?![0-9A-Za-z.])", text))


def parse(text, kind):
    try:
        value = json.loads(text) if text is not None else None
    except ValueError:
        return None
    return value if isinstance(value, kind) else None


def checks_state(rows):
    if not isinstance(rows, list):
        return "unknown"
    if not rows:
        return "none reported"
    results = [str(r.get("conclusion") or r.get("state") or "").upper() for r in rows if isinstance(r, dict)]
    if any(r in {"FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"} for r in results):
        return "failed"
    if any(r not in {"SUCCESS", "NEUTRAL", "SKIPPED"} for r in results):
        return "pending"
    return "passed" if "SUCCESS" in results else "none passed"


def github(root, numbers):
    """Issue and linked-PR snapshot for the scoped issues."""
    # Check results are fetched per linked PR: asking for them across the whole
    # list makes GitHub fail the query on busy repositories.
    pulls = parse(command(root, "gh", "pr", "list", "--state", "all", "--limit", "100", "--json",
                          "number,state,title,headRefName"), list)
    found = {}
    for number in numbers:
        issue = parse(command(root, "gh", "issue", "view", str(number), "--json", "state,title"), dict)
        linked = None
        if pulls is not None:
            linked = [p for p in pulls if mentions(p.get("headRefName"), number)
                      or re.search(rf"#{number}(?![0-9])", p.get("title") or "")]
            for pull in linked:
                if pull.get("state") in {"OPEN", "MERGED"}:
                    detail = parse(command(root, "gh", "pr", "view", str(pull.get("number")), "--json",
                                           "statusCheckRollup"), dict)
                    pull["statusCheckRollup"] = None if detail is None else detail.get("statusCheckRollup")
        found[number] = {"issue": issue, "pulls": linked}
    return found


def issue_rows(numbers, local, remote):
    rows = []
    for number in numbers:
        prepared = None if local is None else [b["name"] for b in local if mentions(b["name"], number)]
        seen = (remote or {}).get(number, {})
        issue, pulls = seen.get("issue"), seen.get("pulls")
        row = {"number": number, "title": (issue or {}).get("title", ""),
               "prepared": "unknown" if prepared is None else ", ".join(prepared) or "no branch found",
               "pr": "unknown", "ci": "unknown", "merged": "unknown",
               "closed": "unknown" if not issue else "yes" if issue.get("state") == "CLOSED" else "no"}
        if pulls is not None:
            current = [p for p in pulls if p.get("state") in {"OPEN", "MERGED"}]
            row["pr"] = ", ".join(f"#{p.get('number')} {str(p.get('state')).lower()}" for p in current) or "none found"
            row["ci"] = ", ".join(checks_state(p.get("statusCheckRollup")) for p in current) or "none found"
            row["merged"] = "yes" if any(p.get("state") == "MERGED" for p in current) else "no"
        rows.append(row)
    return rows


def local_time(value):
    """Parse a GitHub timestamp into local time; None when absent or malformed."""
    try:
        parsed = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed.astimezone() if parsed.tzinfo else None


def on_day(rows, key, day):
    """Rows whose timestamp falls on this local day, newest first; None stays unknown."""
    if rows is None:
        return None
    found = [(local_time(r.get(key)), r) for r in rows if isinstance(r, dict)]
    return [dict(r, when=f"{t:%H:%M}") for t, r in sorted(
        (x for x in found if x[0] and x[0].date() == day), key=lambda x: x[0], reverse=True)]


def repository(root, day):
    """Repository-wide GitHub snapshot. Each part is None when its query failed."""
    since = (day - dt.timedelta(days=1)).isoformat()  # GitHub filters in UTC
    fields = "number,title,url,createdAt,closedAt,stateReason,labels"
    def query(*argv):
        return parse(command(root, "gh", *argv), list)
    return {
        "open": query("issue", "list", "--state", "open", "--limit", str(LIMIT), "--json", fields),
        "closed": query("issue", "list", "--state", "closed", "--search", f"closed:>={since}",
                        "--limit", str(LIMIT), "--json", fields),
        "pulls": query("pr", "list", "--state", "open", "--limit", "100", "--json",
                       "number,title,url,headRefName,isDraft,createdAt"),
        "activity": query("api", "repos/{owner}/{repo}/activity?time_period=day&per_page=100"),
    }


def commits(root, day):
    """Today's commits on local and remote-tracking branches, with where they are."""
    since = f"--since={day.isoformat()}T00:00:00"
    log = command(root, "git", "log", "--branches", "--remotes", since, "-n", str(LIMIT),
                  "--date=format-local:%H:%M", "--format=%H%x00%h%x00%cd%x00%an%x00%P%x00%s")
    main = command(root, "git", "rev-list", since, "origin/main")
    remote = command(root, "git", "rev-list", since, "--remotes")
    if log is None:
        return None
    rows = []
    # Only newline ends a record: subjects may hold other Unicode line breaks.
    for line in [x for x in log.split("\n") if x]:
        sha, short, when, author, parents, subject = line.split("\0", 5)
        if main is None or remote is None:
            where = "unknown"
        else:
            where = "on origin/main" if sha in main.split() else "pushed" if sha in remote.split() else "local only"
        rows.append({"head": short, "when": when, "author": author, "subject": subject,
                     "merge": len(parents.split()) > 1, "where": where})
    return rows


def ongoing(numbers, live, pending, repo):
    """Open issues with a visible sign of work, and what that sign is."""
    if repo["open"] is None:
        return None
    rows = []
    for issue in repo["open"]:
        number = issue.get("number")
        reasons = []
        if live and number in numbers:
            reasons.append("in the running scope")
        named = [b["name"] for b in pending or [] if mentions(b["name"], number)]
        if named:
            reasons.append("unmerged branch " + ", ".join(named))
        for pull in repo["pulls"] or []:
            if (mentions(pull.get("headRefName"), number)
                    or re.search(rf"#{number}(?![0-9])", pull.get("title") or "")):
                reasons.append(f"open PR #{pull.get('number')}")
        if reasons:
            rows.append(dict(issue, why="; ".join(reasons)))
    if not rows and (pending is None or repo["pulls"] is None):
        return None  # a missing source cannot establish that nothing is ongoing
    return rows


class Link:
    def __init__(self, label, url):
        self.label, self.url = label, url


def link(row):
    label, url = f"#{row.get('number')}", str(row.get("url") or "")
    return Link(label, url) if url.startswith("https://github.com/") else label


def section(title, headers, rows, empty):
    """A listing whose unavailable data is never shown as an empty or zero result."""
    if rows is None:
        return f"<h2>{esc(title)}</h2><p class=bad>Unavailable: the query failed.</p>"
    return f"<h2>{esc(title)} ({len(rows)})</h2>" + table(headers, rows, empty)


def repository_view(root, numbers, live, pending, repo, now):
    day = dt.datetime.fromtimestamp(now).astimezone().date()
    done = commits(root, day)
    parts = {}
    if repo is not None:
        parts["open"] = repo["open"]
        parts["opened"] = on_day((repo["open"] or []) + (repo["closed"] or []), "createdAt", day) \
            if repo["open"] is not None and repo["closed"] is not None else None
        parts["closed"] = on_day(repo["closed"], "closedAt", day)
        parts["ongoing"] = ongoing(numbers, live, pending, repo)
        parts["pulls"] = repo["pulls"]
        activity = on_day(repo["activity"], "timestamp", day)
        parts["pushes"] = None if activity is None else [a for a in activity if a.get("activity_type") in {"push", "force_push"}]
        parts["merges"] = None if activity is None else [a for a in activity if a.get("activity_type") in {"pr_merge", "merge_queue_merge"}]
    labels = (("open", "Open issues"), ("opened", "Opened today"), ("closed", "Closed today"),
              ("ongoing", "Ongoing"), ("pulls", "Open PRs"), ("merges", "PR merges today"),
              ("pushes", "Pushes today"), ("commits", "Commits today"))
    parts["commits"] = done
    tiles = []
    for key, label in labels:
        rows = parts.get(key)
        count = "unknown" if rows is None else str(len(rows)) + ("+" if len(rows) >= LIMIT else "")
        tiles.append(f"<div class=tile><strong>{count}</strong>{esc(label)}</div>")
    out = [f"<h2>Repository today ({esc(day)})</h2><div class=tiles>" + "".join(tiles) + "</div>"]

    def issues(rows, extra):
        return None if rows is None else [[link(r), r.get("title"), extra(r)] for r in rows]

    def names(row):
        return ", ".join(str(x.get("name")) for x in row.get("labels") or [] if isinstance(x, dict))

    if repo is None:
        out.append("<p class=muted>Add --github to read issues, pull requests, pushes and merges.</p>")
    else:
        if parts["ongoing"] is not None and (pending is None or repo["pulls"] is None):
            out.append("<p class=bad>The ongoing list is partial: branches or pull requests could not be read.</p>")
        out.append(section("Ongoing issues", ["Issue", "Title", "Why listed"],
                           issues(parts["ongoing"], lambda r: r["why"]), "No open issue shows a sign of work."))
        out.append(section("Issues closed today", ["Issue", "Title", "Closed"],
                           issues(parts["closed"], lambda r: f"{r['when']} {str(r.get('stateReason') or '').lower()}"), "None today."))
        out.append(section("Issues opened today", ["Issue", "Title", "Opened"],
                           issues(parts["opened"], lambda r: r["when"]), "None today."))
        out.append(section("Open pull requests", ["PR", "Title", "Branch"],
                           None if parts["pulls"] is None else
                           [[link(r), r.get("title"), str(r.get("headRefName")) + (" (draft)" if r.get("isDraft") else "")]
                            for r in parts["pulls"]], "None open."))
        for key, title in (("merges", "PR merges today"), ("pushes", "Pushes today")):
            rows = parts[key]
            out.append(section(title, ["Time", "Branch", "By", "New head", "Type"],
                               None if rows is None else
                               [[a["when"], str(a.get("ref", "")).removeprefix("refs/heads/"), obj(a.get("actor")).get("login"),
                                 str(a.get("after", ""))[:8], a.get("activity_type")] for a in rows], "None today."))
    out.append(section("Commits today", ["Time", "Commit", "Where", "Author", "Subject"],
                       None if done is None else
                       [[c["when"], c["head"], c["where"], c["author"], ("[merge] " if c["merge"] else "") + c["subject"]]
                        for c in done], "None today."))
    everything = None
    if repo is not None:
        everything = section("All open issues", ["Issue", "Title", "Labels"],
                             issues(parts["open"], names), "None open.")
    return "\n".join(out), everything


def usage(run):
    """Claude Code's own estimate from the last result event, if one was written."""
    found = None
    try:
        with (run / "events.jsonl").open(encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"result"' in line:
                    event = parse(line, dict)
                    if event and event.get("type") == "result":
                        found = event
    except OSError:
        pass
    return found


def duration(seconds):
    if not isinstance(seconds, (int, float)) or seconds < 0:
        return "unknown"
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}h {minutes}m" if hours else f"{minutes}m {seconds}s" if minutes else f"{seconds}s"


def test_lock(run):
    try:
        with (run.parent / "test.lock").open("rb") as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return "held: a local test is running"
    except FileNotFoundError:
        return "no local test recorded"
    except OSError:
        return "unknown"
    return "free"


def run_facts(run, life, config, progress, now):
    live = life in LIVE
    try:
        started = (run / "slots").stat().st_mtime
    except OSError:
        started = None
    ended = load(run / "outcome.json").get("time")
    end = now if live else ended
    elapsed = duration(end - started) if started and isinstance(end, (int, float)) else "unknown"
    try:
        slots = (run / "slots").read_text().strip()
    except OSError:
        slots = "unknown"
    last = progress.get("last_activity")
    mode = config.get("publication")
    publishing = {"publish": "publish: may push, open and merge pull requests",
                  "local": "local: nothing is published"}.get(mode, "unknown")
    return [
        ["Mode", publishing],
        ["Started", f"{dt.datetime.fromtimestamp(started).astimezone():%Y-%m-%d %H:%M}" if started else "unknown"],
        ["Running time" if live else "Duration", elapsed],
        ["Last event", duration(now - last) + " ago" if isinstance(last, (int, float)) else "none reported"],
        ["Latest activity", progress.get("last_action") or "none reported"],
        ["Brain model", progress.get("brain_model") or "unknown"],
        ["Developer slots", slots],
        ["Opus", "enabled for this run" if config.get("allow_opus") else "not enabled"],
        ["Session guard", "startup observed" if (run / "guard.ready").is_file() else "not observed"],
        ["Unattended", "yes" if config.get("unattended") else "no"],
        ["Time limit", f"{dt.datetime.fromtimestamp(config['deadline']).astimezone():%Y-%m-%d %H:%M}"
                       if isinstance(config.get("deadline"), (int, float)) else "none"],
        ["Stop requested", "yes: draining" if (run / "drain.request").exists() else "no"],
        ["Local test lock", test_lock(run)],
    ]


def active_agents(people, life, now):
    """Agents not reported finished. A stale report shows as UNKNOWN, never as active."""
    if life not in LIVE:
        return []
    rows = []
    for name, r in people:
        if r.get("state") in TERMINAL:
            continue
        first, seen = r.get("first"), age(r, now)
        rows.append([name, view_state(r, life, now), r.get("model") or "unknown",
                     "coordinates the run" if name == "Brain" else r.get("description") or r.get("role"),
                     r.get("phase"), r.get("tool"),
                     duration(now - first) if isinstance(first, (int, float)) else "unknown",
                     duration(seen) + " ago" if seen is not None else "unknown"])
    return rows


def attention(life, outcome, rows, pending):
    items = []
    if life == "NOT_RUNNING" and not outcome:
        items.append("The launcher is gone and no outcome was recorded; inspect appdev recover.")
    if outcome.get("outcome") == "RECOVERY_REQUIRED":
        items.append("Recovery required: " + "; ".join(str(r) for r in outcome.get("reasons", [])))
    if outcome.get("checkpoint_reason") == "blocked":
        items.append("The run ended blocked; read the final report.")
    if life == "DRAIN_REQUESTED":
        items.append("Drain requested; the run is finishing admitted work.")
    if any(comparison(r) == "MISMATCH" for r in rows):
        items.append("A requested model differs from the observed model.")
    if pending:
        local = sum(b["where"] != "pushed" for b in pending)
        noun = "local branch holds" if len(pending) == 1 else "local branches hold"
        items.append(f"{len(pending)} {noun} commits not on origin/main ({local} not pushed as shown).")
    return items


def table(headers, rows, empty):
    if not rows:
        return f"<p class=muted>{esc(empty)}</p>"
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f"<table><tr>{head}</tr>{body}</table>"


def cell(value):
    if isinstance(value, Link):
        return f"<a href=\"{esc(value.url)}\">{esc(value.label)}</a>"
    mark = {"yes": "yes", "passed": "yes", "no": "no", "unknown": "no", "failed": "bad", "MISMATCH": "bad"}
    css = mark.get(value)
    return f"<span class={css}>{esc(value)}</span>" if css else esc(value)


def render(root, run, life, remote=None, refresh=False, now=None, repo=None):
    now = time.time() if now is None else now
    config, progress, outcome = (load(run / n) for n in ("config.json", "progress.json", "outcome.json"))
    registry = obj(progress.get("agent_registry"))
    calls = [r for r in obj(registry.get("calls")).values() if isinstance(r, dict)]
    numbers = [n for n in config.get("issues", []) if type(n) is int]
    pending = branches(root)
    out = ["<!DOCTYPE html><html lang=en><meta charset=utf-8>",
           "<meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'\">"]
    if refresh:
        out.append(f"<meta http-equiv=refresh content={REFRESH_SECONDS}>")
    out.append(f"<title>AppDev: {esc(root.name)}</title><style>{STYLE}</style>")
    out.append(f"<h1>{esc(root.name)} &middot; {esc(life)}</h1>")
    scope = ", ".join(f"#{n}" for n in numbers) or "whole eligible backlog"
    stamp = dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds")
    mode = config.get("publication", "unknown")
    out.append(f"<p class=muted>{esc(run.name)} &middot; {esc(mode)} mode &middot; scope: {esc(scope)} &middot; "
               f"written {esc(stamp)}. Observations only, not proof of tests or merges.</p>")

    items = attention(life, outcome, calls, pending)
    last = progress.get("last_activity")
    if life in LIVE and isinstance(last, (int, float)) and now - last > QUIET_SECONDS:
        items.insert(0, f"No event for {duration(now - last)}; check appdev logs. Silence alone is not a stall.")
    out.append("<h2>Needs attention</h2>")
    out.append("<ul>" + "".join(f"<li>{esc(i, 600)}</li>" for i in items) + "</ul>" if items
               else "<p class=muted>Nothing detected. This does not replace reading the final report.</p>")

    brain = obj(registry.get("brain"))
    people = ([("Brain", brain)] if brain else []) + [(f"Worker {i}", r) for i, r in enumerate(calls, 1)]
    now_rows = active_agents(people, life, now)
    finished = sum(name != "Brain" and r.get("state") in TERMINAL for name, r in people)
    out.append(f"<h2>Agents now ({len(now_rows)})</h2>")
    out.append(table(["Who", "State", "Model", "Task", "Doing", "Tool", "Since first seen", "Last report"], now_rows,
                     "No agent is active: the run is not running." if life not in LIVE else "None reported."))
    out.append(f"<p class=muted>{finished} workers finished. UNKNOWN means no recent report, not necessarily stopped.</p>")
    out.append("<h2>This run</h2>")
    out.append(table(["Fact", "Value"], run_facts(run, life, config, progress, now), ""))

    today, everything = repository_view(root, numbers, life in LIVE, pending, repo, now)
    out.append(today)
    out.append("<h2>Issues in scope</h2>")
    out.append(table(["Issue", "Local branch", "Pull request", "CI", "Merged", "Closed"],
                     [[f"#{r['number']} {r['title']}", r["prepared"], r["pr"], r["ci"], r["merged"], r["closed"]]
                      for r in issue_rows(numbers, pending, remote)],
                     "This run has no explicit issue scope."))
    if numbers and remote is None:
        out.append("<p class=muted>Add --github to read pull request, CI and issue state.</p>")

    out.append("<h2>All agents in this run</h2>")
    people.sort(key=lambda item: item[1].get("state") in TERMINAL)
    out.append(table(["Who", "State", "Model", "Routing", "Task", "Last report"],
                     [[name, view_state(r, life, now), r.get("model") or "unknown",
                       "" if name == "Brain" else comparison(r), r.get("description") or r.get("role"), r.get("phase")]
                      for name, r in people[:25]], "No agent activity observed."))

    requested = distribution(calls)[0]
    result = usage(run)
    cost = (result or {}).get("total_cost_usd")
    estimate = f"${cost:.2f}" if isinstance(cost, (int, float)) else "not reported until the run ends"
    out.append("<h2>Usage and problems</h2>")
    out.append(table(["Measure", "Value"], [
        ["Workers requested by model", ", ".join(f"{k} {v}" for k, v in requested.items() if v) or "none"],
        ["Tool calls", progress.get("tool_calls", "unknown")],
        ["Tool errors", progress.get("tool_errors", "unknown")],
        ["Estimated usage (API-equivalent, not a subscription charge)", estimate],
        ["Outcome", outcome.get("outcome") or "not recorded"]], ""))

    out.append("<h2>Local branches not in origin/main</h2>")
    if pending is None:
        out.append("<p class=muted>Unavailable: git or origin/main could not be read.</p>")
    else:
        out.append(table(["Branch", "Head", "Commits ahead", "Last commit", "Remote"],
                         [[b["name"], b["head"], b["ahead"], b["date"], b["where"]] for b in pending], "None."))
        out.append("<p class=muted>Based on the last fetch. Squash-merged branches can still appear here.</p>")

    try:
        lines = (run / "activity.log").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    recent = [line for line in lines if ACTIVITY.match(line)][-15:]
    out.append("<h2>Recent activity</h2>")
    out.append("<pre>" + "\n".join(esc(line) for line in recent) + "</pre>" if recent else "<p class=muted>None.</p>")
    try:
        report = (run / "final-report.md").read_text(encoding="utf-8", errors="replace")[:20000]
        out.append("<h2>Final report</h2><pre>" + html.escape(report) + "</pre>")
    except OSError:
        pass
    if everything:
        out.append(everything)
    return "\n".join(out) + "\n"


def write(path, text):
    """Replace atomically with a private file so a reloading browser sees a whole page."""
    handle, temporary = tempfile.mkstemp(prefix=".dashboard-", dir=path.parent)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    args = sys.argv[1:]
    if len(args) < 2 or set(args[2:]) - {"--watch", "--github"}:
        sys.exit("usage: appdev_dashboard.py CHECKOUT RUN_DIRECTORY [--watch] [--github]")
    root, run = Path(args[0]), Path(args[1])
    watch, use_github = "--watch" in args, "--github" in args
    target = run.parent / "dashboard.html"
    remote, repo, fetched = None, None, 0.0
    announced = False
    unknown = 0
    try:
        while True:
            life = lifecycle(run)
            # A hook or status command briefly holding the control lock reads as
            # UNKNOWN; do not mistake that for the end of the run.
            if life == "UNKNOWN" and unknown < UNKNOWN_RETRIES:
                unknown += 1
                time.sleep(1)
                continue
            if life != "UNKNOWN":
                unknown = 0
            live = life in LIVE
            numbers = [n for n in load(run / "config.json").get("issues", []) if type(n) is int]
            # Always refetch for the final page so it does not keep an old snapshot.
            if use_github and (not live or time.time() - fetched >= GITHUB_SECONDS):
                remote, repo = github(root, numbers), repository(root, dt.date.today())
                fetched = time.time()
            write(target, render(root, run, life, remote, refresh=watch and live, repo=repo))
            if not announced:
                print(f"Dashboard: {target.as_uri()}", flush=True)
                announced = True
            if not watch or not live:
                return 0
            time.sleep(REFRESH_SECONDS)
    except KeyboardInterrupt:
        return 130
    except OSError as exc:
        print(f"appdev: dashboard unavailable ({type(exc).__name__})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
