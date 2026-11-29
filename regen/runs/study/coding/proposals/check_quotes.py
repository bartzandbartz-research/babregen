"""Check one proposal: schema, sums, and every quote against the file it is quoted from."""
import pathlib
import sys
import tomllib

STUDY = pathlib.Path(__file__).resolve().parents[2]
REPO = STUDY.parents[2]
CATEGORIES = ["missing knowledge", "ambiguous knowledge", "byte-level pinning",
              "generator error", "harness error"]
ROLES = {"score", "records", "rebuild", "evaluation", "gap report"}


def norm(line):
    return line.strip()


def check_quote(run, quote, errors, where):
    for key in ("role", "file", "line", "text"):
        if key not in quote:
            errors.append(f"{where}: quote without {key}")
            return
    if quote["role"] not in ROLES:
        errors.append(f"{where}: role {quote['role']!r}")
    name = quote["file"]
    path = (REPO / name) if name.startswith(("tests/", "src/")) else (STUDY / run / name)
    if not path.is_file() or ".." in name:
        errors.append(f"{where}: no file {name}")
        return
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    wanted = [norm(part) for part in quote["text"].split("\n")]
    if not 1 <= len(wanted) <= 6:
        errors.append(f"{where}: a quote has 1 to 6 lines, this one {len(wanted)}")
    first = quote["line"] - 1
    found = [norm(line) for line in lines[first:first + len(wanted)]]
    excerpt = len(wanted) == 1 and len(found) == 1 and len(wanted[0]) >= 20 and wanted[0] in found[0]
    if found != wanted and not excerpt:
        errors.append(f"{where}: {name}:{quote['line']} reads {found!r}, quoted {wanted!r}")


def check(run):
    errors = []
    path = pathlib.Path(__file__).with_name(run + ".toml")
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    record = tomllib.loads((STUDY / run / "run.toml").read_text(encoding="utf-8"))
    if data.get("run") != run:
        errors.append("run does not name the run")
    if data.get("final_attempt") != record["final"]["attempt"]:
        errors.append("final_attempt differs from run.toml")
    if data.get("category") not in CATEGORIES:
        errors.append(f"category {data.get('category')!r}")
    if data.get("confidence") not in ("high", "medium", "low"):
        errors.append("confidence")
    if data.get("gap_report") not in ("yes", "partly", "no"):
        errors.append("gap_report")
    for key in ("dominant_cause", "reason", "gap_report_comment"):
        if not str(data.get(key, "")).strip():
            errors.append(f"{key} is empty")
    groups = data.get("group", [])
    if not 1 <= len(groups) <= 6:
        errors.append(f"{len(groups)} groups")
    if not 1 <= data.get("dominant_group", 0) <= len(groups):
        errors.append("dominant_group")
    elif groups[data["dominant_group"] - 1].get("category") != data.get("category"):
        errors.append("the category of the run is not that of its dominant group")
    tests = {test for group in groups for test in group.get("tests", [])}
    if len(tests) != data.get("evaluations_failed"):
        errors.append(f"the groups name {len(tests)} distinct evaluations, evaluations_failed is "
                      f"{data.get('evaluations_failed')}")
    if groups and max(g.get("evaluations", 0) for g in groups) != groups[data.get("dominant_group", 1) - 1].get("evaluations"):
        errors.append("the dominant group is not the one with the most evaluations")
    quotes = data.get("quote", [])
    if data.get("gap_report") in ("yes", "partly") and not quotes:
        errors.append("gap_report yes or partly needs a quote of report.md")
    for number, quote in enumerate(quotes, 1):
        check_quote(run, quote, errors, f"quote {number}")
    for index, group in enumerate(groups, 1):
        where = f"group {index}"
        for key in ("title", "expected", "delivered"):
            if not str(group.get(key, "")).strip():
                errors.append(f"{where}: {key} is empty")
        if group.get("category") not in CATEGORIES:
            errors.append(f"{where}: category")
        if len(group.get("tests", [])) != group.get("evaluations"):
            errors.append(f"{where}: tests and evaluations differ in number")
        roles = [quote.get("role") for quote in group.get("quote", [])]
        if "score" not in roles or "rebuild" not in roles:
            errors.append(f"{where}: needs a quote of role score and one of role rebuild")
        if "records" not in roles and not str(group.get("records_searched", "")).strip():
            errors.append(f"{where}: needs a records quote or records_searched")
        if not 1 <= len(roles) <= 6:
            errors.append(f"{where}: {len(roles)} quotes")
        for number, quote in enumerate(group.get("quote", []), 1):
            check_quote(run, quote, errors, f"{where}, quote {number}")
    return errors


if __name__ == "__main__":
    problems = check(sys.argv[1])
    print("\n".join(problems) if problems else "ok")
    sys.exit(1 if problems else 0)
