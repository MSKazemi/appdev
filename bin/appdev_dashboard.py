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
import appdev_report as report
from appdev_routing import comparison, distribution

LIVE = {"STARTING", "RUNNING", "DRAIN_REQUESTED", "FINALIZING"}
REFRESH_SECONDS = 15
LIMIT = 1000
QUIET_SECONDS = 600
UNKNOWN_RETRIES = 5
ORIGIN = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9_.-]+)")
GITHUB_SECONDS = 60
PR_DETAILS = 20
RUNS = 8
VIEWS = (("overview", "Overview"), ("board", "Work board"), ("branches", "Branches & PRs"), ("runs", "Runs"))
EVIDENCE = {"Observed": "obs", "Claimed": "cla", "Verified": "ver"}
ACTIVITY = re.compile(r"\[\d\d:\d\d:\d\d\] \[(AGENT REQUEST|TASK|TOOL ERROR|ROUTING WARN)\] ")
STYLE = """
:root{color-scheme:light dark;--fg:#14171c;--muted:#59606d;--line:#dde1e7;--card:#fff;--bg:#f5f6f8;--bar:#14171c;
--obs-bg:#e7eefc;--obs:#1f4fb8;--cla-bg:#fff4d6;--cla:#6b4a00;--ver-bg:#e6f4ea;--ver:#1a6b30;--bad-bg:#fdecea;--bad:#b42318}
@media (prefers-color-scheme:dark){:root{--fg:#e8ebef;--muted:#a9b0bc;--line:#333a46;--card:#1b1f27;--bg:#111419;--bar:#0b0d11;
--obs-bg:#1d2b4a;--obs:#9dbbff;--cla-bg:#3a2e10;--cla:#f2cf7a;--ver-bg:#163222;--ver:#8fd6a5;--bad-bg:#3d1a17;--bad:#ff9b8f}}
body{font:14px/1.5 system-ui,sans-serif;margin:0;background:var(--bg);color:var(--fg)}
header{background:var(--bar);color:#fff;padding:10px 24px;display:flex;flex-wrap:wrap;gap:8px 24px;align-items:center}
header strong{font-size:17px}header .sub{color:#b8bec9;font-size:13px}
nav{display:flex;flex-wrap:wrap;gap:4px;flex-grow:1}
nav a{color:#d5d9e0;text-decoration:none;padding:9px 13px;border-radius:6px}
nav a:hover{background:#2a3040}
main{max-width:1360px;margin:0 auto;padding:20px 24px 40px}
.view{display:none}.view:target{display:block}body:not(:has(.view:target)) #overview{display:block}
body:not(:has(.view:target)) nav a[href="#overview"],body:has(#overview:target) nav a[href="#overview"],
body:has(#board:target) nav a[href="#board"],body:has(#branches:target) nav a[href="#branches"],
body:has(#runs:target) nav a[href="#runs"]{background:#2a3040;color:#fff;font-weight:600}
@media print{.view{display:block}nav{display:none}}
h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:22px 0 8px}
.box{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 18px;margin:12px 0}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;background:var(--card)}
th,td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:500;font-size:12px}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--card);border:1px solid var(--line);padding:10px;font-size:12px}
code,.mono{font-family:ui-monospace,monospace;font-size:13px}
.tiles{display:flex;flex-wrap:wrap;gap:8px}.tile{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px 14px;min-width:110px}
.tile strong{display:block;font-size:20px}
.muted{color:var(--muted)}.yes{color:var(--ver);font-weight:600}.no{color:var(--muted)}.bad{color:var(--bad);font-weight:600}
.ev{display:inline-block;font-size:11px;font-weight:700;padding:1px 6px;border-radius:4px;white-space:nowrap}
.obs{background:var(--obs-bg);color:var(--obs)}.cla{background:var(--cla-bg);color:var(--cla)}.ver{background:var(--ver-bg);color:var(--ver)}
.need{border-bottom:1px solid var(--line);padding:10px 0}.need:last-child{border-bottom:0}
.kind{font-size:11px;font-weight:700;text-transform:uppercase;letter-spacing:.04em;margin-right:8px}
.kind.problem{color:var(--bad)}
.board{display:grid;grid-template-columns:repeat(5,minmax(220px,1fr));gap:12px;overflow-x:auto}
.col{background:var(--line);border-radius:10px;padding:10px;display:flex;flex-direction:column;gap:8px;min-width:0}
.col h2{margin:2px 4px;display:flex;justify-content:space-between}
.card{background:var(--card);border-radius:8px;padding:10px;display:flex;flex-direction:column;gap:4px;overflow-wrap:anywhere}
.split{display:flex;flex-wrap:wrap;gap:16px}.split>*{flex:1 1 460px;min-width:0}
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
        rows.append({"name": name, "sha": sha, "head": sha[:8], "ahead": ahead, "date": date, "where": where})
    return rows


def mentions(text, number):
    """A branch-name number token; dates, versions and hashes do not count."""
    text = re.sub(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "-", text or "")
    return bool(re.search(rf"(?<![0-9A-Za-z.]){number}(?![0-9A-Za-z.])", text))


def title_issues(title):
    """Issue references in a pull request title; "PR #N" names another pull request."""
    return {int(x) for x in re.findall(r"(?<![Pp][Rr] )(?<![Pp]ull request )#([0-9]{1,6})(?![0-9])", title or "")}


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
                      or number in title_issues(p.get("title"))]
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
                       "number,title,url,headRefName,headRefOid,isDraft,createdAt"),
        "activity": query("api", "repos/{owner}/{repo}/activity?time_period=day&per_page=100"),
    }


def pull_details(root, pulls):
    """Checks and review state of the newest open pull requests, one query each."""
    found = {}
    for pull in (pulls or [])[:PR_DETAILS]:
        detail = parse(command(root, "gh", "pr", "view", str(pull.get("number")), "--json",
                               "statusCheckRollup,reviewDecision"), dict)
        if detail is not None:
            found[pull.get("number")] = {"checks": checks_state(detail.get("statusCheckRollup")),
                                         "review": str(detail.get("reviewDecision") or "").lower() or "none"}
    return found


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
                    or number in title_issues(pull.get("title"))):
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
    """Repository-wide sections, keyed so each view can place its own."""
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
    out = {"tiles": f"<h2>Repository today ({esc(day)})</h2><div class=tiles>" + "".join(tiles) + "</div>",
           "closed_today": parts.get("closed"), "board": "", "github": "", "everything": ""}

    def issues(rows, extra):
        return None if rows is None else [[link(r), r.get("title"), extra(r)] for r in rows]

    def names(row):
        return ", ".join(str(x.get("name")) for x in row.get("labels") or [] if isinstance(x, dict))

    if repo is None:
        out["board"] = out["github"] = "<p class=muted>Add --github to read issues, pull requests, pushes and merges.</p>"
    else:
        board = []
        if parts["ongoing"] is not None and (pending is None or repo["pulls"] is None):
            board.append("<p class=bad>The ongoing list is partial: branches or pull requests could not be read.</p>")
        board.append(section("Ongoing issues", ["Issue", "Title", "Why listed"],
                             issues(parts["ongoing"], lambda r: r["why"]), "No open issue shows a sign of work."))
        board.append(section("Issues closed today", ["Issue", "Title", "Closed"],
                             issues(parts["closed"], lambda r: f"{r['when']} {str(r.get('stateReason') or '').lower()}"), "None today."))
        board.append(section("Issues opened today", ["Issue", "Title", "Opened"],
                             issues(parts["opened"], lambda r: r["when"]), "None today."))
        out["board"] = "\n".join(board)
        github_parts = [section("Open pull requests", ["PR", "Title", "Branch", "Checks", "Review"],
                                None if parts["pulls"] is None else
                                [[link(r), r.get("title"), str(r.get("headRefName")) + (" (draft)" if r.get("isDraft") else ""),
                                  obj(repo.get("details")).get(r.get("number"), {}).get("checks", "unknown"),
                                  obj(repo.get("details")).get(r.get("number"), {}).get("review", "unknown")]
                                 for r in parts["pulls"]], "None open.")]
        for key, title in (("merges", "PR merges today"), ("pushes", "Pushes today")):
            rows = parts[key]
            github_parts.append(section(title, ["Time", "Branch", "By", "New head", "Type"],
                                        None if rows is None else
                                        [[a["when"], str(a.get("ref", "")).removeprefix("refs/heads/"), obj(a.get("actor")).get("login"),
                                          str(a.get("after", ""))[:8], a.get("activity_type")] for a in rows], "None today."))
        out["github"] = "\n".join(github_parts)
        out["everything"] = section("All open issues", ["Issue", "Title", "Labels"],
                                    issues(parts["open"], names), "None open.")
    out["commits"] = section("Commits today", ["Time", "Commit", "Where", "Author", "Subject"],
                             None if done is None else
                             [[c["when"], c["head"], c["where"], c["author"], ("[merge] " if c["merge"] else "") + c["subject"]]
                              for c in done], "None today.")
    return out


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
                     "coordinates the run" if name == "Brain" else r.get("task") or r.get("description") or r.get("role"),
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


class Html(str):
    """Markup assembled here from escaped parts; never built from raw data."""


def table(headers, rows, empty):
    if not rows:
        return f"<p class=muted>{esc(empty)}</p>"
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell(c)}</td>" for c in row) + "</tr>" for row in rows)
    return f"<div class=scroll><table><tr>{head}</tr>{body}</table></div>"


def cell(value):
    if isinstance(value, Html):
        return value
    if isinstance(value, Link):
        return f"<a href=\"{esc(value.url)}\">{esc(value.label)}</a>"
    mark = {"yes": "yes", "passed": "yes", "no": "no", "unknown": "no", "failed": "bad", "MISMATCH": "bad"}
    css = mark.get(value)
    return f"<span class={css}>{esc(value)}</span>" if css else esc(value)


def badge(kind, source=""):
    """Where a status comes from: seen live, said by a report, or confirmed by git or GitHub."""
    tip = f' title="{esc(source)}"' if source else ""
    return Html(f'<span class="ev {EVIDENCE[kind]}"{tip}>{kind}</span>')


def lock_holder(state):
    """The recorded test-lock holder, only while that process still has the lock open."""
    try:
        lines = (state / "test.holder").read_text(encoding="utf-8", errors="replace").split("\n")
        pid, started = int(lines[0]), int(lines[1])
        if not os.path.samefile(f"/proc/{pid}/fd/7", state / "test.lock"):
            return None
    except (OSError, ValueError, IndexError):
        return None
    return {"pid": pid, "started": started, "run": lines[2] if len(lines) > 2 else "",
            "command": (lines[4] if len(lines) > 4 else "").strip()}


def numbers_in(text):
    """Issue-number tokens in a branch name; dates, versions and hashes do not count."""
    text = re.sub(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", "-", text or "")
    return sorted({int(x) for x in re.findall(r"(?<![0-9A-Za-z.])([0-9]{1,6})(?![0-9A-Za-z.])", text)})


def worktrees(root):
    found = {}
    for record in (command(root, "git", "worktree", "list", "--porcelain") or "").split("\n\n"):
        fields = dict(line.split(" ", 1) for line in record.splitlines() if " " in line)
        if "branch" in fields:
            found[fields["branch"].removeprefix("refs/heads/")] = fields["worktree"]
    return found


MERGES = {}


def branch_rows(root, state, pending, repo):
    """Unmerged local branches with trial merge, worktree, pull request and checkpoint claim."""
    if pending is None:
        return None
    common = (command(root, "git", "rev-parse", "--path-format=absolute", "--git-common-dir") or "").strip()
    base = (command(root, "git", "rev-parse", "--verify", "-q", "origin/main") or "").strip()
    trees = worktrees(root)
    pulls = None if repo is None or repo.get("pulls") is None else {p.get("headRefName"): p for p in repo["pulls"]}
    details = obj((repo or {}).get("details"))
    rows = []
    for b in pending:
        sha = b["sha"]
        counts = (command(root, "git", "rev-list", "--left-right", "--count", f"origin/main...{sha}") or "? ?").split()
        key = (sha, base)
        if key not in MERGES:
            MERGES[key] = report.merge_state(root, Path(common), sha) if common and base else "unknown"
        row = {"name": b["name"], "head": b["head"], "issues": numbers_in(b["name"]),
               "ahead": counts[-1], "behind": counts[0], "merge": MERGES[key], "remote": b["where"],
               "worktree": None, "pr": None, "pr_differs": False, "checks": "-", "review": "-", "claim": None}
        if b["name"] in trees:
            status = command(trees[b["name"]], "git", "status", "--porcelain")
            row["worktree"] = "unknown" if status is None else f"{len([x for x in status.split(chr(10)) if x])} changed"
        if pulls is None:
            row["pr"] = row["checks"] = row["review"] = "unknown"
        elif b["name"] in pulls:
            pull = pulls[b["name"]]
            row["pr"] = pull.get("number")
            row["pr_differs"] = bool(pull.get("headRefOid")) and pull.get("headRefOid") != sha
            row["checks"] = obj(details.get(pull.get("number"))).get("checks", "unknown")
            row["review"] = obj(details.get(pull.get("number"))).get("review", "unknown")
        claim = report.claims(state, b["name"], sha)
        if claim:
            row["claim"] = {"run": claim[0], "text": claim[1]}
        rows.append(row)
    return rows


def needs_you(items, rows, repo):
    """What the operator should look at, problems first, each with its evidence source."""
    found = [{"kind": "Run", "problem": True, "title": text, "next": "", "evidence": "Observed", "source": "run state"}
             for text in items]
    conflicts = [r["name"] for r in rows or [] if r["merge"].startswith("conflicts") and not integration(r["name"])]
    if conflicts:
        found.append({"kind": "Conflict", "problem": True,
                      "title": (f"{conflicts[0]} conflicts" if len(conflicts) == 1 else f"{len(conflicts)} branches conflict")
                      + " with origin/main", "next": ("" if len(conflicts) == 1 else ", ".join(conflicts[:6]) + (" ... " if len(conflicts) > 6 else ". "))
                      + "Merge or rebase main before publishing.", "evidence": "Verified", "source": "git trial merge"})
    for r in rows or []:
        if r["pr_differs"]:
            found.append({"kind": "Diverged", "problem": True, "title": f"{r['name']}: local head differs from PR #{r['pr']}",
                          "next": "Decide which head is current before pushing.", "evidence": "Verified", "source": "git and GitHub"})
    details = obj((repo or {}).get("details"))
    for pull in (repo or {}).get("pulls") or []:
        state = obj(details.get(pull.get("number")))
        title = f"PR #{pull.get('number')}: {clean_text(pull.get('title'))}"
        if state.get("checks") == "failed":
            found.append({"kind": "Failing check", "problem": True, "title": title, "next": "Open its failing check.",
                          "evidence": "Verified", "source": "GitHub"})
        elif state.get("checks") == "passed" and state.get("review") != "approved" and not pull.get("isDraft"):
            found.append({"kind": "Review", "problem": False, "title": title, "next": "Checks passed; ready for your review.",
                          "evidence": "Verified", "source": "GitHub"})
    redundant = [r["name"] for r in rows or [] if r["merge"].startswith("adds nothing")]
    if redundant:
        found.append({"kind": "Clean-up", "problem": False, "title": f"{len(redundant)} branch(es) add nothing to origin/main",
                      "next": "Preview with appdev clean; nothing is deleted from this page.", "evidence": "Verified", "source": "git"})
    return sorted(found, key=lambda x: not x["problem"])


def integration(name):
    """AppDev's local integration branches combine others for testing; they are never published."""
    return name.startswith("integration/")


def clean_text(value, limit=120):
    text = "".join(c if c.isprintable() else " " for c in str(value or ""))
    return text if len(text) <= limit else text[:limit] + "..."


OUTCOME = {"CHECKPOINT_RECORDED": "yes", "RECOVERY_REQUIRED": "bad", "running": "obs"}
STAGES = ("In progress", "Queued in this run", "Prepared locally", "PR open", "Done today")


def board(numbers, live, people, rows, repo, closed):
    """Issues with a sign of work, by stage, each card naming its evidence."""
    titles = {i.get("number"): i.get("title") for i in (repo or {}).get("open") or [] if isinstance(i, dict)}
    pulls = (repo or {}).get("pulls") or []
    details = obj((repo or {}).get("details"))
    working = {}
    if live:
        for name, r in people:
            if name != "Brain" and r.get("state") not in TERMINAL:
                text = str(r.get("task") or r.get("description") or "")
                for n in [int(x) for x in re.findall(r"#([0-9]{1,6})(?![0-9])", text)]:
                    working.setdefault(n, clean_text(text))
    linked = {}
    for pull in pulls:
        for n in set(numbers_in(pull.get("headRefName"))) | title_issues(pull.get("title")):
            linked.setdefault(n, pull)
    prepared = {}
    for r in rows or []:
        for n in [] if integration(r["name"]) else r["issues"]:
            prepared.setdefault(n, r)
    cards = {stage: [] for stage in STAGES}
    for n in sorted(set(working) | set(linked) | set(prepared) | (set(numbers) if live else set())):
        card = {"issue": n, "title": clean_text(titles.get(n, "")), "badges": []}
        if n in working:
            stage, card["detail"] = "In progress", working[n]
            card["badges"].append(("Observed", "an active worker names this issue"))
        elif n in linked:
            pull = linked[n]
            state = obj(details.get(pull.get("number")))
            stage = "PR open"
            card["detail"] = f"PR #{pull.get('number')} · checks {state.get('checks', 'unknown')} · review {state.get('review', 'unknown')}"
            card["badges"].append(("Verified", "GitHub"))
        elif n in prepared:
            r = prepared[n]
            stage, card["detail"] = "Prepared locally", f"{r['name']} · {r['ahead']} ahead · {r['merge']}"
            card["badges"].append(("Verified", "the branch exists locally (git)"))
            if r["claim"]:
                card["badges"].append(("Claimed", f"{r['claim']['run']}: {r['claim']['text']}"))
        else:
            stage, card["detail"] = "Queued in this run", "in the run's issue scope; no work seen yet"
            card["badges"].append(("Observed", "run configuration"))
        if titles and n not in titles and repo and repo.get("open") is not None:
            card["detail"] += " · issue not open"
        cards[stage].append(card)
    for issue in closed or []:
        cards["Done today"].append({"issue": issue.get("number"), "title": clean_text(issue.get("title")),
                                    "detail": f"closed {issue.get('when')}", "badges": [("Verified", "GitHub")]})
    return cards


FRICTION = {}


def run_rows(state, current, live):
    """Recent runs, newest first. Friction is read only from finished runs, once each."""
    rows, totals = [], {}
    with tempfile.TemporaryDirectory(prefix="appdev-dashboard-") as scratch:
        for run in reversed(report.runs(state)[-RUNS:]):
            config, outcome, progress = (load(run / n) for n in ("config.json", "outcome.json", "progress.json"))
            running = live and run.name == current.name
            result = None if running else usage(run)
            try:
                started = (run / "config.json").stat().st_mtime
            except OSError:
                started = None
            took = (result or {}).get("duration_ms")
            if isinstance(took, (int, float)):
                elapsed = duration(took / 1000)
            elif started and isinstance(outcome.get("time"), (int, float)):
                elapsed = duration(outcome["time"] - started)
            else:
                elapsed = "running" if running else "unknown"
            cost = (result or {}).get("total_cost_usd")
            calls = [r for r in obj(obj(progress.get("agent_registry")).get("calls")).values() if isinstance(r, dict)]
            requested = distribution(calls)[0]
            scope = ", ".join(f"#{n}" for n in config.get("issues", []) if type(n) is int) or "whole backlog"
            reasons = outcome.get("reasons") if isinstance(outcome.get("reasons"), list) else []
            row = {"run": run.name, "started": f"{dt.datetime.fromtimestamp(started).astimezone():%Y-%m-%d %H:%M}" if started else "unknown",
                   "outcome": "running" if running else outcome.get("outcome") or "no outcome recorded",
                   "why": clean_text("; ".join(str(r) for r in reasons) or outcome.get("checkpoint_reason") or ""),
                   "mode": f"{config.get('publication', 'unknown')} · {scope}", "duration": elapsed,
                   "cost": f"${cost:.2f}" if isinstance(cost, (int, float)) else "unknown",
                   "workers": ", ".join(f"{k} {v}" for k, v in requested.items() if v) or "none",
                   "report": (run / "final-report.md").as_uri() if (run / "final-report.md").is_file() else None}
            rows.append(row)
            if not running:
                try:
                    size = (run / "events.jsonl").stat().st_size
                except OSError:
                    size = None
                key = (str(run), size)
                if key not in FRICTION:
                    found, denials, _ = report.friction(run, Path(scratch))
                    FRICTION[key] = dict(found, **{"guard refusals": sum(denials.values())})
                for name, count in FRICTION[key].items():
                    totals[name] = totals.get(name, 0) + count
    return rows, totals


def render(root, run, life, remote=None, refresh=False, now=None, repo=None, github_age=None, data=None):
    now = time.time() if now is None else now
    config, progress, outcome = (load(run / n) for n in ("config.json", "progress.json", "outcome.json"))
    registry = obj(progress.get("agent_registry"))
    calls = [r for r in obj(registry.get("calls")).values() if isinstance(r, dict)]
    numbers = [n for n in config.get("issues", []) if type(n) is int]
    live = life in LIVE
    pending = branches(root)
    rows = branch_rows(root, run.parent, pending, repo)
    out = ["<!DOCTYPE html><html lang=en><meta charset=utf-8>",
           "<meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'\">",
           "<meta name=viewport content=\"width=device-width, initial-scale=1\">"]
    if refresh:
        out.append(f"<meta http-equiv=refresh content={REFRESH_SECONDS}>")
    out.append(f"<title>AppDev: {esc(root.name)}</title><style>{STYLE}</style>")
    stamp = dt.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds")
    fresh = "GitHub not read" if github_age is None else f"GitHub read {duration(github_age)} ago"
    out.append(f"<header><div><strong>AppDev</strong> <span class=sub>{esc(root.name)} &middot; {esc(life)}</span></div>"
               "<nav aria-label=Views>" + "".join(f'<a href="#{k}">{esc(v)}</a>' for k, v in VIEWS) + "</nav>"
               f"<span class=sub>written {esc(stamp)} &middot; {esc(fresh)} &middot; read-only</span></header><main>")

    # Overview
    items = attention(life, outcome, calls, pending)
    last = progress.get("last_activity")
    if live and isinstance(last, (int, float)) and now - last > QUIET_SECONDS:
        items.insert(0, f"No event for {duration(now - last)}; check appdev logs. Silence alone is not a stall.")
    needs = needs_you(items, rows, repo)
    brain = obj(registry.get("brain"))
    people = ([("Brain", brain)] if brain else []) + [(f"Worker {i}", r) for i, r in enumerate(calls, 1)]
    now_rows = active_agents(people, life, now)
    finished = sum(name != "Brain" and r.get("state") in TERMINAL for name, r in people)
    result = usage(run)
    cost = (result or {}).get("total_cost_usd")
    estimate = f"${cost:.2f}" if isinstance(cost, (int, float)) else "not reported until the run ends"
    facts = run_facts(run, life, config, progress, now)
    fact = dict(facts)
    scope = ", ".join(f"#{n}" for n in numbers) or "whole eligible backlog"
    mode = config.get("publication", "unknown")
    view = ['<section class=view id=overview><h1>Overview</h1>',
            f"<p class=muted>{esc(run.name)} &middot; {esc(mode)} mode &middot; scope: {esc(scope)}. "
            "Observations only, not proof of tests or merges.</p><div class=tiles>"]
    for label, value in (("State", life), ("Mode", mode), ("Running time" if live else "Duration", fact.get("Running time", fact.get("Duration"))),
                         ("Time limit", fact["Time limit"]), ("Active agents", str(len(now_rows))), ("Developer slots", fact["Developer slots"]),
                         ("Estimated usage", estimate if isinstance(cost, (int, float)) else "after the run")):
        view.append(f"<div class=tile><strong>{esc(value, 60)}</strong>{esc(label)}</div>")
    view.append("</div>")
    if live:
        view.append("<p class=muted>To stop: run <code>appdev stop</code> in the checkout. It drains admitted work; this page changes nothing.</p>")
    view.append(f"<h2>Needs you ({len(needs)})</h2><div class=box>")
    if needs:
        for n in needs:
            view.append(f"<div class=need><span class=\"kind{' problem' if n['problem'] else ''}\">{esc(n['kind'])}</span>"
                        f"{badge(n['evidence'], n['source'])} <strong>{esc(n['title'], 600)}</strong>"
                        + (f"<div class=muted>{esc(n['next'])}</div>" if n["next"] else "") + "</div>")
    else:
        view.append("<p class=muted>Nothing detected. This does not replace reading the final report.</p>")
    view.append("</div>")
    view.append(f"<h2>Agents now ({len(now_rows)}) {badge('Observed', 'agent registry of this run')}</h2>")
    view.append(table(["Who", "State", "Model", "Task", "Doing", "Tool", "Since first seen", "Last report"], now_rows,
                      "No agent is active: the run is not running." if not live else "None reported."))
    view.append(f"<p class=muted>{finished} workers finished. UNKNOWN means no recent report, not necessarily stopped.</p>")
    holder = lock_holder(run.parent)
    if holder:
        view.append(f"<p><strong>Test lock held {esc(duration(now - holder['started']))}</strong> by "
                    f"{esc(holder['run'] or 'a command outside a run')}: <code>{esc(holder['command'])}</code></p>")
    view.append("<h2>This run</h2>" + table(["Fact", "Value"], facts, ""))
    repo_parts = repository_view(root, numbers, live, pending, repo, now)
    view.append(repo_parts["tiles"])
    try:
        lines = (run / "activity.log").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        lines = []
    recent = [line for line in lines if ACTIVITY.match(line)][-15:]
    view.append("<h2>Recent activity</h2>")
    view.append("<pre>" + "\n".join(esc(line) for line in recent) + "</pre>" if recent else "<p class=muted>None.</p>")
    try:
        report_text = (run / "final-report.md").read_text(encoding="utf-8", errors="replace")[:20000]
        view.append("<h2>Final report " + badge("Claimed", "written by the Brain") + "</h2><pre>" + html.escape(report_text) + "</pre>")
    except OSError:
        pass
    out.append("\n".join(view) + "</section>")

    # Work board
    cards = board(numbers, live, people, rows, repo, repo_parts["closed_today"])
    view = ["<section class=view id=board><h1>Work board</h1>",
            "<p class=muted>Issues showing a sign of work. Badges say where each stage comes from; hover them for the source.</p>",
            "<div class=board>"]
    for stage in STAGES:
        view.append(f"<div class=col><h2><span>{esc(stage)}</span><span>{len(cards[stage])}</span></h2>")
        for c in cards[stage][:40]:
            view.append(f"<div class=card><div><strong>#{esc(c['issue'])}</strong> "
                        + " ".join(badge(k, s) for k, s in c["badges"]) + "</div>"
                        + (f"<div>{esc(c['title'])}</div>" if c["title"] else "")
                        + f"<div class=muted>{esc(c['detail'])}</div></div>")
        if len(cards[stage]) > 40:
            view.append(f"<p class=muted>and {len(cards[stage]) - 40} more</p>")
        view.append("</div>")
    view.append("</div>")
    if repo is None:
        view.append("<p class=muted>Without --github the board shows only local branches and this run's scope.</p>")
    view.append("<h2>Issues in scope</h2>")
    view.append(table(["Issue", "Local branch", "Pull request", "CI", "Merged", "Closed"],
                      [[f"#{r['number']} {r['title']}", r["prepared"], r["pr"], r["ci"], r["merged"], r["closed"]]
                       for r in issue_rows(numbers, pending, remote)],
                      "This run has no explicit issue scope."))
    if numbers and remote is None:
        view.append("<p class=muted>Add --github to read pull request, CI and issue state.</p>")
    view.append(repo_parts["board"])
    view.append(repo_parts["everything"])
    out.append("\n".join(view) + "</section>")

    # Branches and pull requests
    view = ["<section class=view id=branches><h1>Branches &amp; PRs</h1>",
            "<p class=muted>Local branches not in origin/main as last fetched; this page never fetches. "
            "Merge results come from trial merges that write nothing.</p>",
            "<h2>Local branches not in origin/main</h2>"]
    if rows is None:
        view.append("<p class=muted>Unavailable: git or origin/main could not be read.</p>")
    else:
        def pr_cell(r):
            if r["pr"] in (None, "unknown"):
                return "unknown (add --github)" if repo is None else r["pr"] or "none open"
            return f"#{r['pr']}" + (" (head differs)" if r["pr_differs"] else "")
        view.append(table(["Branch", "Issue", "Ahead / behind", "Merge into main", "Remote", "Worktree", "Pull request",
                           "Checks", "Checkpoint claim"],
                          [[Html(f"<span class=mono>{esc(r['name'])}</span><div class=muted>{esc(r['head'])}</div>"),
                            ", ".join(f"#{n}" for n in r["issues"]) or "-", f"{r['ahead']} / {r['behind']}",
                            Html(("" if r["merge"] == "unknown" else str(badge("Verified", "git trial merge")) + " ") + esc(r["merge"])),
                            r["remote"], r["worktree"] or "-", pr_cell(r), r["checks"],
                            Html(str(badge("Claimed", r["claim"]["run"])) + " " + esc(r["claim"]["text"])) if r["claim"] else "-"]
                           for r in rows], "None."))
        view.append("<p class=muted>Based on the last fetch. Squash-merged branches can still appear here. "
                    "To delete redundant branches, preview with <code>appdev clean</code>.</p>")
    view.append(repo_parts["github"])
    view.append(repo_parts["commits"])
    out.append("\n".join(view) + "</section>")

    # Runs
    history, friction = run_rows(run.parent, run, live)
    view = ["<section class=view id=runs><h1>Runs</h1>",
            "<p class=muted>Costs are Claude Code's API-equivalent estimates, not subscription charges.</p>",
            f"<h2>Recent runs ({len(history)})</h2>",
            table(["Run", "Started", "Outcome", "Mode / scope", "Duration", "Est. cost", "Workers requested", "Report"],
                  [[h["run"], h["started"], Html(f'<span class={OUTCOME.get(h["outcome"], "muted")}>{esc(h["outcome"])}</span>' + (f"<div class=muted>{esc(h['why'])}</div>" if h["why"] else "")),
                    h["mode"], h["duration"], h["cost"], h["workers"],
                    Link("final report", h["report"]) if h["report"] else "-"] for h in history], "No recorded runs."),
            "<h2>Friction in finished runs</h2>",
            table(["Measure", "Count"], [[k, v] for k, v in sorted(friction.items()) if v], "None recorded."),
            "<p class=muted>From the same logs as <code>appdev retro</code>; run it for per-run detail and replayed refusals.</p>"]
    requested = distribution(calls)[0]
    view.append("<h2>Usage and problems in this run</h2>")
    view.append(table(["Measure", "Value"], [
        ["Workers requested by model", ", ".join(f"{k} {v}" for k, v in requested.items() if v) or "none"],
        ["Tool calls", progress.get("tool_calls", "unknown")],
        ["Tool errors", progress.get("tool_errors", "unknown")],
        ["Estimated usage (API-equivalent, not a subscription charge)", estimate],
        ["Outcome", outcome.get("outcome") or "not recorded"]], ""))
    view.append("<h2>All agents in this run</h2>")
    people.sort(key=lambda item: item[1].get("state") in TERMINAL)
    view.append(table(["Who", "State", "Model", "Routing", "Task", "Last report"],
                      [[name, view_state(r, life, now), r.get("model") or "unknown",
                        "" if name == "Brain" else comparison(r), r.get("task") or r.get("description") or r.get("role"), r.get("phase")]
                       for name, r in people[:25]], "No agent activity observed."))
    out.append("\n".join(view) + "</section></main>")

    if data is not None:
        data.update({"written": stamp, "run": run.name, "state": life, "facts": dict(facts), "estimate": estimate,
                     "needs": needs, "agents_now": now_rows, "test_lock_holder": holder,
                     "board": {k: [dict(c, badges=[{"evidence": e, "source": s} for e, s in c["badges"]]) for c in v]
                               for k, v in cards.items()},
                     "branches": rows, "runs": history, "friction": friction})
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
                repo["details"] = pull_details(root, repo["pulls"])
                fetched = time.time()
            data = {}
            page = render(root, run, life, remote, refresh=watch and live, repo=repo,
                          github_age=time.time() - fetched if use_github else None, data=data)
            write(target, page)
            write(target.with_suffix(".json"), json.dumps(data, indent=1, default=str) + "\n")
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
