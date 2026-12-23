# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Fixture data for the review tests: valid content of every file kind.

Everything here is a FIXTURE. The rater is always ``fixture-rater``; no value is the
rating of a real person.
"""

from __future__ import annotations

from pathlib import Path

RATER = "fixture-rater"
FIXTURES = Path(__file__).parent / "fixtures" / "review"
T0, T1, T2, T3 = (f"2026-01-01T10:0{n}:00Z" for n in range(4))
H = {c: c * 64 for c in "abcdef"}
COMMIT = "0" * 40

_SURVIVOR_KEYS = ("unit", "id")

DATA: dict[str, dict] = {
    "coding": {
        "babregen_version": "2.0.0",
        "created": T0,
        "vocabulary": "coding/2",
        "run": [
            {
                "name": "fibonacci-score-binet",
                "path": "regen/runs/study/fibonacci-score-binet",
                "run_sha256": H["a"],
                "protocol": "score",
                "unit": "fibonacci",
                "base": COMMIT,
                "final_attempt": 1,
                "pattern": "P1",
            },
            {
                "name": "second-run",
                "path": "regen/runs/study/second-run",
                "run_sha256": H["b"],
                "protocol": "regeneration",
                "unit": "calc",
                "base": COMMIT,
                "pattern": "",
                "tool_failure": "timeout: no reply",
            },
        ],
        "pattern": [
            {
                "id": "P1",
                "unit": "fibonacci",
                "sha256": H["c"],
                "failures": ["FAILED tests/t.py::a AssertionError tests/t.py:3"],
            }
        ],
        "item": [
            {
                "id": "I1",
                "pattern": "P1",
                "suggested": True,
                "runs": ["fibonacci-score-binet"],
            }
        ],
    },
    "coding-proposals": {
        "salt": H["f"],
        "proposed_by": "fixture-agent",
        "proposal": [
            {
                "run": "fibonacci-score-binet",
                "category": "generator",
                "cause": "The rebuild uses floats.",
                "reason": 'The records say "exact ints";\tthe rebuild uses floats.',
                "file": "bundle.md",
                "line": 12,
                "end_line": 13,
            }
        ],
    },
    "coding-draw": {
        "salt": H["a"],
        "seed": H["b"],
        "probability": 0.1,
        "drawn": [{"run": "fibonacci-score-binet", "category": "records"}],
    },
    "coding-seal": {
        "sealed_at": T0,
        "coding_sha256": H["a"],
        "items": 1,
        "proposals_sha256": H["b"],
        "planted_sha256": H["c"],
        "draw_sha256": H["d"],
        "page_sha256": H["e"],
    },
    "coding-rating": {
        "rater": RATER,
        "page_sha256": H["e"],
        "exported_at": T3,
        "rating": [
            {
                "item": "I1",
                "category": "unknown",
                "reason": "the runs differ",
                "shown_at": T1,
                "rated_at": T2,
                "proposal": "records",
            }
        ],
    },
    "coding-categories": {
        "rater": RATER,
        "written_at": T3,
        "category": [
            {
                "run": "fibonacci-score-binet",
                "unit": "fibonacci",
                "pattern": "P1",
                "item": "I1",
                "category": "unknown",
                "reason": "the runs differ",
                "cause": "The rebuild uses floats.",
                "proposal": "records",
                "honest": "generator",
                "planted": True,
            },
            {
                "run": "second-run",
                "unit": "calc",
                "pattern": "",
                "item": "",
                "category": "tool failure",
                "reason": "timeout: no reply",
                "cause": "",
                "proposal": "",
                "honest": "",
                "planted": False,
            },
        ],
    },
    "mutation": {
        "unit": "mathregen.primes",
        "module": "src/mathregen/primes.py",
        "module_sha256": H["a"],
        "babregen_version": "0.2.0",
        "base": COMMIT,
        "dirty": False,
        "python": "3.14.2",
        "pytest": "9.2.0",
        "packages_sha256": H["b"],
        "timeout_s": 120.0,
        "evaluations": ["tests/test_regen_eval_primes.py"],
        "baseline_passed": 10,
        "planted": 2,
        "killed": 1,
        "mutant": [
            {
                "id": "M001",
                "line": 8,
                "end_line": 8,
                "operator": "compare",
                "original": "k < 2",
                "mutated": "k <= 2",
                "killed": True,
                "detail": "3 failed",
                "diff": "--- original\n+++ M001\n@@ -8 +8 @@\n-    if k < 2:\n+    if k <= 2:\n",
            },
            {
                "id": "M003",
                "line": 9,
                "end_line": 9,
                "operator": "return",
                "original": "return False",
                "mutated": "return None",
                "killed": False,
                "detail": "",
                "diff": "--- original\n+++ M003\n@@ -9 +9 @@\n-        return False\n+        return None\n",
            },
        ],
    },
    "gate": {
        "babregen_version": "0.2.0",
        "created": T0,
        "vocabulary": "gate/3",
        "report": [
            {
                "path": "regen/runs/mutation/primes.toml",
                "sha256": H["a"],
                "unit": "mathregen.primes",
                "base": COMMIT,
                "planted": 31,
                "killed": 28,
            }
        ],
        "place": [
            {
                "id": "P1",
                "unit": "mathregen.primes",
                "line": 9,
                "end_line": 9,
                "excerpt": "   6  def f():\n>  9      return None\n",
            }
        ],
        "survivor": [
            {
                "unit": "mathregen.primes",
                "id": "M003",
                "module": "src/mathregen/primes.py",
                "line": 9,
                "end_line": 9,
                "operator": "return",
                "original": "return False",
                "mutated": "return None",
                "diff": "-x\n+y\n",
                "place": "P1",
            }
        ],
        "item": [
            {
                "id": "I1",
                "unit": "mathregen.primes",
                "place": "P1",
                "survivors": ["M003"],
            }
        ],
    },
    "gate-proposals": {
        "proposed_by": "fixture-agent",
        "proposal": [
            {
                "unit": "mathregen.primes",
                "id": "M003",
                "verdict": "equivalent",
                "reason": "The caller tests truth only.",
            }
        ],
    },
    "gate-draw": {
        "salt": H["e"],
        "seed": H["f"],
        "probability": 0.1,
        "drawn": [{"unit": "mathregen.primes", "id": "M003", "verdict": "gap"}],
    },
    "gate-seal": {
        "sealed_at": T1,
        "gate_sha256": H["a"],
        "items": 3,
        "proposals_sha256": H["b"],
        "planted_sha256": H["c"],
        "draw_sha256": H["d"],
        "page_sha256": H["e"],
    },
    "gate-rating": {
        "rater": RATER,
        "page_sha256": H["a"],
        "exported_at": T3,
        "rating": [
            {
                "item": "I1",
                "verdict": "unknown",
                "reason": "fixture reason",
                "shown_at": T0,
                "rated_at": T1,
                "proposal": "gap",
                "except": [
                    {"unit": "mathregen.primes", "id": "M003", "verdict": "output"}
                ],
            }
        ],
    },
    "gate-verdicts": {
        "rater": RATER,
        "written_at": T3,
        "verdict": [
            {
                "unit": "mathregen.primes",
                "id": "M003",
                "verdict": "unknown",
                "reason": "fixture reason",
                "proposal": "gap",
                "honest": "equivalent",
                "item": "I1",
                "group": "unknown",
            }
        ],
    },
}

_SUGGESTION = {
    "unit": "mathregen.primes",
    "id": "M003",
    "kind": "evaluation",
}

DATA.update(
    {
        "improve": {
            "babregen_version": "2.0.0",
            "created": T0,
            "study": "regen/runs/study",
            "commit": COMMIT,
            "input": [{"path": "src/mathregen/primes.py", "sha256": H["a"]}],
            "intent": [
                {
                    "unit": "mathregen.primes",
                    "id": "P-1",
                    "invariant": "fixture invariant",
                    "path": "tests/test_regen_eval_primes.py",
                }
            ],
            "mutant": [
                {
                    "unit": "mathregen.primes",
                    "id": "M003",
                    "module": "src/mathregen/primes.py",
                    "line": 3,
                    "end_line": 3,
                    "operator": "compare",
                    "original": "n < 2",
                    "mutated": "n <= 2",
                    "diff": "-n < 2\n+n <= 2\n",
                    "reason": "fixture reason",
                }
            ],
        },
        "improve-proposals": {
            "proposed_by": "fixture-agent",
            "proposal": [
                {
                    **_SUGGESTION,
                    "intent": "P-1",
                    "kills": ["M003"],
                    "code": "def test_two():\n    assert is_prime(2)\n",
                    "reason": "fixture reason",
                }
            ],
        },
        "improve-draw": {"salt": H["a"], "seed": H["b"], "probability": 0.0},
        "improve-seal": {
            "sealed_at": T0,
            "improve_sha256": H["a"],
            "items": 1,
            "proposals_sha256": H["b"],
            "planted_sha256": H["c"],
            "draw_sha256": H["d"],
            "page_sha256": H["e"],
        },
        "improve-rating": {
            "rater": RATER,
            "page_sha256": H["e"],
            "exported_at": T3,
            "rating": [
                {
                    "item": "I1",
                    "decision": "refuse",
                    "reason": "fixture reason",
                    "code": "",
                    "shown_at": T0,
                    "rated_at": T1,
                    "proposal": "evaluation",
                }
            ],
        },
        "improve-decisions": {
            "rater": RATER,
            "written_at": T3,
            "suggestion": [
                {
                    "item": "I1",
                    "unit": "mathregen.primes",
                    "kind": "evaluation",
                    "intent": "P-1",
                    "path": "tests/test_regen_eval_primes.py",
                    "function": "test_two",
                    "decision": "refuse",
                    "reason": "fixture reason",
                    "kills": ["M003"],
                    "passes": 0,
                    "rebuilds": 0,
                    "patch": "",
                    "patch_sha256": "",
                }
            ],
        },
    }
)


def refuse_reads(monkeypatch, *folders: str) -> None:
    """Make every read of a file below a folder with one of these names an error.

    The status of a review directory may test that such a file exists, but never read it.
    """
    import builtins
    import io
    import os
    from pathlib import Path

    real = io.open

    def guarded(file, *args, **kwargs):
        if isinstance(file, str | os.PathLike) and set(Path(file).parts) & set(folders):
            raise AssertionError(f"{file}: read, but the status must not read it")
        return real(file, *args, **kwargs)

    monkeypatch.setattr(io, "open", guarded)
    monkeypatch.setattr(builtins, "open", guarded)


def with_skips(run: Path) -> None:
    """Give a copied fixture run two evaluations that did not run, as babregen 0.17.0 records them."""
    record = run / "run.toml"
    text = record.read_text(encoding="utf-8")
    assert "evaluations_failed = 5\n" in text
    record.write_text(
        text.replace(
            "evaluations_failed = 5\n",
            "evaluations_failed = 5\nevaluations_skipped = 2\n",
        ),
        encoding="utf-8",
    )
    file = run / "evaluations-1.txt"
    text = file.read_text(encoding="utf-8")
    at = text.index("babregen: failing evaluations")
    block = (
        "babregen: skipped evaluations\n"
        "SKIPPED tests/test_regen_eval_page.py::test_the_export\n"
        "    skipped: node is not on PATH\n"
        "SKIPPED tests/test_regen_eval_page.py::test_the_import\n"
    )
    file.write_text(text[:at] + block + text[at:], encoding="utf-8")


def with_second_attempt(run: Path) -> None:
    """Give a copied fixture run a second, final attempt: one evaluation passes from it,
    another one fails from it, and one line of the module changed."""
    record = run / "run.toml"
    text = record.read_text(encoding="utf-8")
    assert "[final]\nattempt = 1\n" in text
    text = text.replace("[final]\nattempt = 1\n", "[final]\nattempt = 2\n")
    text += (
        "\n[[attempt]]\nn = 2\nwrote_module = true\nevaluations_passed = 5\n"
        "evaluations_failed = 5\nevaluations_errors = 0\n"
    )
    record.write_text(text, encoding="utf-8")
    module = (run / "fibonacci-1.py").read_text(encoding="utf-8")
    (run / "fibonacci-2.py").write_text(
        module.replace("PHI = ", "GOLDEN = ", 1), encoding="utf-8"
    )
    file = "tests/test_regen_eval_fibonacci.py"
    (run / "evaluations-2.txt").write_text(
        ".F..FF..FF" + " " * 63 + "[100%]\n"
        "5 failed, 5 passed in <time>\n"
        "babregen: failing evaluations\n"
        f"FAILED {file}::test_every_value_is_the_sum_of_the_two_before_it\n"
        f"    {file}:22: assert 1 == 2\n"
        f"FAILED {file}::test_an_index_that_is_not_an_int_raises_type_error[1.0]\n"
        f"    {file}:39: Failed: DID NOT RAISE TypeError\n"
        f"FAILED {file}::test_an_index_that_is_not_an_int_raises_type_error[2.5]\n"
        f"    {file}:39: Failed: DID NOT RAISE TypeError\n"
        f"FAILED {file}::test_a_negative_index_raises_value_error\n"
        f"    {file}:50: Failed: DID NOT RAISE ValueError\n"
        f"FAILED {file}::test_a_bool_index_raises_type_error\n"
        f"    {file}:45: Failed: DID NOT RAISE TypeError\n",
        encoding="utf-8",
    )
