# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""``babregen add deviation DIR``: one block of ``deviations.toml`` without an editor.

The file of the deviations was written with ``cat >>`` and a here-document, where a typing
error gives a file that no tool reads (study of 2026-12-11).
"""

from __future__ import annotations

import tomllib

from babregen.cli import main


def run(repo, *args):
    return main(["--root", str(repo), *args])


def study_of(repo):
    study = repo / "regen" / "runs" / "study"
    study.mkdir(parents=True)
    return study


def test_a_deviation_is_appended_as_one_block_and_counted(repo, capsys):
    study = study_of(repo)
    said = 'Clause 8 says "three tries".\n  The server was down at the  second try.'
    assert (
        run(repo, "add", "deviation", str(study), "--clause", "8", "--text", said) == 0
    )
    out = capsys.readouterr().out
    assert "appended the deviation D1" in out and "deviations.toml" in out
    first = (study / "deviations.toml").read_text(encoding="utf-8")
    assert first == (
        "[[deviation]]\n"
        'id = "D1"\n'
        "clause = 8\n"
        'text = "Clause 8 says \\"three tries\\". The server was down at the second try."\n'
    )
    assert (
        run(repo, "add", "deviation", str(study), "--clause", "13", "--text", "x y")
        == 0
    )
    both = (study / "deviations.toml").read_text(encoding="utf-8")
    assert both.startswith(first + "\n[[deviation]]\n")  # the first block is untouched
    blocks = tomllib.loads(both)["deviation"]
    assert [(b["id"], b["clause"], b["text"]) for b in blocks] == [
        (
            "D1",
            8,
            'Clause 8 says "three tries". The server was down at the second try.',
        ),
        ("D2", 13, "x y"),
    ]
    # an id of one's own is kept, and the count goes on
    assert run(repo, "add", "deviation", str(study), "--clause", "1", "--text", "z",
               "--id", "late-1") == 0  # fmt: skip
    assert (
        run(repo, "add", "deviation", str(study), "--clause", "1", "--text", "w") == 0
    )
    ids = [
        b["id"]
        for b in tomllib.loads((study / "deviations.toml").read_text())["deviation"]
    ]
    assert ids == ["D1", "D2", "late-1", "D4"]


def test_a_dry_run_prints_the_block_and_writes_nothing(repo, capsys):
    study = study_of(repo)
    assert run(repo, "add", "deviation", str(study), "--clause", "2", "--text", "t",
               "--dry-run") == 0  # fmt: skip
    assert (
        capsys.readouterr().out == '[[deviation]]\nid = "D1"\nclause = 2\ntext = "t"\n'
    )
    assert not (study / "deviations.toml").exists()


def test_an_odd_value_or_an_odd_file_is_refused_and_nothing_is_written(repo, capsys):
    study = study_of(repo)
    for args, said in (
        (("--clause", "0", "--text", "t"), "--clause"),
        (("--clause", "2", "--text", "  \n "), "--text: say what happened"),
        (("--clause", "2", "--text", "t", "--id", "1 x"), "--id"),
    ):
        assert run(repo, "add", "deviation", str(study), *args) == 2
        assert said in capsys.readouterr().err
        assert not (study / "deviations.toml").exists()
    assert run(repo, "add", "deviation", str(repo / "nowhere"), "--clause", "2",
               "--text", "t") == 2  # fmt: skip
    assert "is not a directory" in capsys.readouterr().err
    assert (
        run(repo, "add", "deviation", str(study), "--clause", "2", "--text", "t") == 0
    )
    capsys.readouterr()
    assert run(repo, "add", "deviation", str(study), "--clause", "2", "--text", "t",
               "--id", "D1") == 2  # fmt: skip
    assert "already holds the id D1" in capsys.readouterr().err
    # a file that is not what the command writes is left as it is
    path = study / "deviations.toml"
    for odd, said in (
        ("[[deviation]\n", "invalid TOML"),
        ('note = "x"\n', "unknown key 'note'"),
        ('[[deviation]]\nid = "D1"\n', "lacks clause, text"),
    ):
        path.write_text(odd, encoding="utf-8")
        assert (
            run(repo, "add", "deviation", str(study), "--clause", "2", "--text", "t")
            == 2
        )
        assert said in capsys.readouterr().err
        assert path.read_text(encoding="utf-8") == odd


def test_a_block_that_repeats_the_clause_and_the_text_is_refused(repo, capsys):
    """The command was called twice with the same words (study of 2026-12-12)."""
    study = study_of(repo)
    said = "The commit of the second rating was not pushed on its own."
    assert (
        run(repo, "add", "deviation", str(study), "--clause", "13", "--text", said) == 0
    )
    before = (study / "deviations.toml").read_bytes()
    capsys.readouterr()
    # The same words again, also with other white space and another id: refused.
    again = "The commit of the  second rating\nwas not pushed on its own."
    for extra in ([], ["--id", "late"], ["--dry-run"]):
        assert (
            run(
                repo,
                "add",
                "deviation",
                str(study),
                "--clause",
                "13",
                "--text",
                again,
                *extra,
            )
            != 0
        )
        assert "D1" in capsys.readouterr().err
        assert (study / "deviations.toml").read_bytes() == before
    # The same text on another clause, or another text on the same clause, is a new block.
    assert (
        run(repo, "add", "deviation", str(study), "--clause", "8", "--text", said) == 0
    )
    assert (
        run(
            repo,
            "add",
            "deviation",
            str(study),
            "--clause",
            "13",
            "--text",
            said + " More.",
        )
        == 0
    )
    held = tomllib.loads((study / "deviations.toml").read_text(encoding="utf-8"))[
        "deviation"
    ]
    assert [b["id"] for b in held] == ["D1", "D2", "D3"]
