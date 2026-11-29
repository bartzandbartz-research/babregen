"""Take the file that coding.html wrote into coding/coding-author.toml and check it.

    python3 regen/runs/study/coding/intake.py ~/Downloads/coding-author.toml
"""
import pathlib
import sys
import tomllib

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_page  # noqa: E402

FROM = ["dominant_cause", "bundle_evidence", "candidate_evidence", "evaluations_affected", "other_causes"]


def problems_of(data):
    problems = []
    runs = data.get("run", [])
    if [run.get("name") for run in runs] != build_page.ORDER:
        return ["the file does not hold the seven runs in their order"]
    for run in runs:
        name = run["name"]
        proposal, record, _ = build_page.load(name)
        expected = build_page.data_for_export(name, proposal, record)
        if run.get("category") not in build_page.CATEGORIES:
            problems.append(f"{name}: category {run.get('category')!r}")
        if run.get("confidence") not in ("high", "medium", "low"):
            problems.append(f"{name}: confidence")
        if run.get("gap_report_names_cause") not in ("yes", "partly", "no"):
            problems.append(f"{name}: gap_report_names_cause")
        for key in ("started_at", "ended_at"):
            if len(str(run.get(key, ""))) != 20:
                problems.append(f"{name}: {key} is missing")
        if not str(run.get("started_at", "")) <= str(run.get("ended_at", "")):
            problems.append(f"{name}: ended before it started")
        if run.get("proposal_category") != proposal["category"]:
            problems.append(f"{name}: proposal_category is not that of the proposal")
        followed = run.get("proposal_followed")
        if not isinstance(followed, bool):
            problems.append(f"{name}: proposal_followed")
        elif followed:
            if run.get("category") != proposal["category"]:
                problems.append(f"{name}: follows the proposal with another category")
            for key in FROM + (["reason"] if "reason" in run.get("from_proposal", []) else []):
                if key not in run.get("from_proposal", []) or run.get(key) != expected[key]:
                    problems.append(f"{name}: {key} is not the text of the proposal")
        else:
            if run.get("from_proposal"):
                problems.append(f"{name}: does not follow the proposal but takes fields from it")
            if not str(run.get("reason", "")).strip():
                problems.append(f"{name}: no reason")
    return problems


def main(source):
    text = pathlib.Path(source).expanduser().read_text(encoding="utf-8")
    data = tomllib.loads(text)
    problems = problems_of(data)
    if problems:
        print("not taken in:\n" + "\n".join(problems))
        return 1
    (HERE / "coding-author.toml").write_text(text, encoding="utf-8")
    print(f"{'run':30} {'category':20} {'proposal':20} follows conf.  gap     minutes")
    for run in data["run"]:
        start, end = (int(run[k][11:13]) * 60 + int(run[k][14:16]) + int(run[k][17:19]) / 60
                      for k in ("started_at", "ended_at"))
        print(f"{run['name']:30} {run['category']:20} {run['proposal_category']:20} "
              f"{'yes' if run['proposal_followed'] else 'no':7} {run['confidence']:6} "
              f"{run['gap_report_names_cause']:7} {(end - start) % 1440:.0f}")
    print("written: coding/coding-author.toml")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
