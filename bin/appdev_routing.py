"""Declared dispatch policy and read-only model-family evidence for AppDev."""
import re

POLICY = "explicit-v1"
ROUTES = {"routine": "haiku", "review": "sonnet", "complex": "sonnet", "escalation": "sonnet"}
FAMILIES = ("haiku", "sonnet", "opus", "fable")
FAMILY = r"(haiku|sonnet|opus|fable)"
CURRENT_ID = re.compile(r"claude-" + FAMILY + r"-[0-9]+(?:-[0-9]+)*(?:-latest)?")
LEGACY_ID = re.compile(r"claude-[0-9]+(?:-[0-9]+)*-" + FAMILY + r"(?:-[0-9]{8}|-latest)?")


def admission_error(args, allow_opus=False):
    """Require an explicit alias consistent with the Brain's declared task class."""
    description = args.get("description")
    category, sep, reason = description.partition(":") if isinstance(description, str) else ("", "", "")
    if category == "critical":
        if not allow_opus:
            return "Model routing: critical: (Opus) was not enabled for this run; use complex: or escalation: with model=sonnet."
        if not reason.strip() or args.get("model") != "opus":
            return "Model routing: critical requires a concrete reason and explicit model=opus."
        return ""
    if not sep or category not in ROUTES or not reason.strip():
        return ("Model routing: start description with routine:, review:, complex: or escalation: "
                "followed by a concise task-specific reason. Routine work uses Haiku; the other classes use Sonnet.")
    expected = ROUTES[category]
    if args.get("model") != expected:
        return f"Model routing: {category} requires explicit model={expected}. Retry with the correct alias; do not omit it."
    return ""


def model_family(value):
    """Recognize exact aliases and first-party versioned IDs, not substrings."""
    if not isinstance(value, str) or not value or len(value) > 80:
        return "unknown"
    if value in FAMILIES:
        return value
    match = CURRENT_ID.fullmatch(value) or LEGACY_ID.fullmatch(value)
    return match.group(1) if match else "unknown"


def observed_families(row):
    # Old snapshots contain only the latest observed model. Do not treat
    # absent telemetry as evidence that the requested model actually ran.
    if isinstance(row.get("observed_families"), list):
        return {v for v in row["observed_families"] if isinstance(v, str) and v in FAMILIES}
    family = model_family(row.get("model"))
    return {family} if family != "unknown" else set()


def unknown_observation(row):
    if "unknown_observation" in row:
        return bool(row["unknown_observation"])
    return bool(row.get("model")) and model_family(row.get("model")) == "unknown"


def remember_request(row, model):
    if not model:
        return
    previous = row.get("requested_model")
    if previous and previous != model:
        row["request_conflict"] = True
    else:
        row["requested_model"] = model


def remember_observation(row, model):
    if not model:
        return
    families = observed_families(row)
    family = model_family(model)
    row["unknown_observation"] = unknown_observation(row) or family == "unknown"
    if family != "unknown":
        families.add(family)
    row["observed_families"] = sorted(families)
    row["model"] = model


def comparison(row):
    requested = model_family(row.get("requested_model"))
    if requested == "unknown" or row.get("request_conflict"):
        return "UNKNOWN"
    observed = observed_families(row)
    if observed - {requested}:
        return "MISMATCH"
    if observed == {requested} and not unknown_observation(row):
        return "MATCH"
    return "UNKNOWN"


def distribution(rows):
    """Count unique invocations, not assistant events or token usage."""
    requested = {k: 0 for k in (*FAMILIES, "unknown")}
    observed = dict(requested)
    comparisons = {k: 0 for k in ("MATCH", "MISMATCH", "UNKNOWN")}
    for row in rows:
        family = "unknown" if row.get("request_conflict") else model_family(row.get("requested_model"))
        requested[family] += 1
        families = observed_families(row)
        for family in families:
            observed[family] += 1
        if not families or unknown_observation(row):
            observed["unknown"] += 1
        comparisons[comparison(row)] += 1
    return requested, observed, comparisons
