# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.studyplan (regen/units/studyplan.toml).

The strict loading and writing of regen/ui.toml and of a plan file. They bind to the
public contract and build every file below a temporary directory.
"""

from __future__ import annotations

import re

import pytest

from babregen import studyplan as config
from babregen._tools import ConfigurationError

pytestmark = pytest.mark.regen


def test_a_missing_file_gives_the_defaults(tmp_path):
    assert config.load_ui(tmp_path) == config.UiConfig()


def test_ui_toml_round_trips(tmp_path):
    chosen = config.UiConfig(protocol="my-protocol")
    path = config.write_ui(tmp_path, chosen)
    assert path == tmp_path / "regen" / "ui.toml"
    assert path.read_text().splitlines()[1] == "format = 1"
    assert config.load_ui(tmp_path) == chosen


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = 1\nprojects = []\n", "unknown key 'projects'"),
        ("format = 1\nprotocol = '../x'\n", "not a decision id"),
    ],
)
def test_ui_toml_is_strict_and_names_the_file(tmp_path, text, message):
    (tmp_path / "regen").mkdir()
    (tmp_path / "regen" / "ui.toml").write_text(text)
    with pytest.raises(ConfigurationError) as caught:
        config.load_ui(tmp_path)
    assert str(tmp_path / "regen" / "ui.toml") in str(caught.value)
    assert message in str(caught.value)


def test_a_ui_toml_of_babregen_0_13_with_pilots_is_refused_with_the_way_out(tmp_path):
    path = tmp_path / "regen" / "ui.toml"
    path.parent.mkdir()
    path.write_text('format = 1\npilots = ["samplepkg.core"]\nprotocol = "x"\n')
    with pytest.raises(ConfigurationError) as caught:
        config.load_ui(tmp_path)
    message = str(caught.value)
    assert str(path) in message
    assert "pilots is no longer a key of this file since babregen 0.14" in message
    assert "delete the line" in message


def test_the_study_is_a_name_below_regen_runs_and_is_left_out_if_not_set(tmp_path):
    assert config.UiConfig().study_dir == ""
    plain = config.write_ui(tmp_path, config.UiConfig()).read_text()
    assert "study" not in plain
    chosen = config.UiConfig(protocol="my-protocol", study="study-2")
    path = config.write_ui(tmp_path, chosen)
    assert 'study = "study-2"' in path.read_text()
    assert config.load_ui(tmp_path) == chosen
    assert chosen.study_dir == "regen/runs/study-2"
    for name in ("a/b", "../x", ".hidden", "-x", "with space", *config.RESERVED):
        path.write_text(f'format = 1\nstudy = "{name}"\n')
        with pytest.raises(ConfigurationError) as caught:
            config.load_ui(tmp_path)
        assert str(path) in str(caught.value) and "study directory" in str(caught.value)
    path.write_text("format = 1\nstudy = 1\n")
    with pytest.raises(ConfigurationError, match="study must be a string"):
        config.load_ui(tmp_path)


PLAN = """
[plan]
units = ["samplepkg.core.calc"]
seeds = [1, 2, 3]
mutate_timeout = 10
attempts = 3
tries = 2

[[plan.controls]]
name = "calc-positive"
unit = "samplepkg.core.calc"
expected = "accepted"

[[plan.controls]]
name = "calc_minus"
unit = "samplepkg.core.calc"
expected = "rejected"
"""


def _ui(root, text: str) -> None:
    (root / "regen").mkdir(exist_ok=True)
    (root / "regen" / "ui.toml").write_text(text, encoding="utf-8")


def test_the_plan_of_a_study_is_a_table_of_the_tracked_file(tmp_path):
    """Decision D1: the plan of a study as data. It is read strictly, it survives a write
    of the interface byte for byte in its values, and it needs the study directory."""
    head = 'format = 1\nstudy = "study"\n'
    _ui(tmp_path, head + PLAN)
    ui = config.load_ui(tmp_path)
    plan = ui.plan
    assert plan is not None and [c.name for c in plan.controls] == [
        "calc-positive",
        "calc_minus",
    ]
    assert plan.control("calc_minus").expected == "rejected"
    assert plan.control("nope") is None
    assert plan.runs == tuple(("samplepkg.core.calc", seed) for seed in (1, 2, 3))
    assert (plan.mutate_timeout, plan.attempts, plan.tries) == (10, 3, 2)
    # the interface writes the file when the protocol changes: the plan is kept
    config.write_ui(
        tmp_path, config.UiConfig(protocol="other", study=ui.study, plan=plan)
    )
    again = config.load_ui(tmp_path)
    assert again.plan == plan and again.protocol == "other"
    # a file without the table has no plan, and a plan may leave its limits open
    _ui(tmp_path, head)
    assert config.load_ui(tmp_path).plan is None
    _ui(tmp_path, head + '[plan]\nunits = ["a.b"]\n')
    open_ = config.load_ui(tmp_path).plan
    assert (open_.mutate_timeout, open_.attempts, open_.tries, open_.runs) == (
        None,
        None,
        None,
        (),
    )


def test_the_plan_may_name_the_files_of_the_setup(tmp_path):
    """The key ``setup`` lists file names below ``<study>/setup/``, and a write keeps it."""
    head = 'format = 1\nstudy = "study"\n'
    text = head + PLAN.replace(
        "mutate_timeout = 10",
        'mutate_timeout = 10\nsetup = ["model-sha256.txt", "pytest.log"]',
    )
    _ui(tmp_path, text)
    ui = config.load_ui(tmp_path)
    assert ui.plan.setup == config.SETUP_FILES
    config.write_ui(tmp_path, ui)
    assert config.load_ui(tmp_path) == ui
    for odd, said in (
        ('["a/b.txt"]', "is not the name of a file"),
        ('["x.log", "x.log"]', "setup lists a file twice"),
        ('"pytest.log"', "plan.setup must be an array"),
    ):
        _ui(tmp_path, text.replace('["model-sha256.txt", "pytest.log"]', odd))
        with pytest.raises(ConfigurationError, match=said):
            config.load_ui(tmp_path)


def test_a_control_may_name_what_its_candidate_is_made_from(tmp_path):
    """The key ``source`` of a control is optional, and a write keeps it."""
    head = 'format = 1\nstudy = "study"\n'
    text = head + PLAN.replace(
        'expected = "rejected"', 'expected = "rejected"\nsource = "docstring"'
    )
    _ui(tmp_path, text)
    ui = config.load_ui(tmp_path)
    assert [c.source for c in ui.plan.controls] == ["", "docstring"]
    config.write_ui(tmp_path, ui)
    assert config.load_ui(tmp_path) == ui
    assert (tmp_path / "regen" / "ui.toml").read_text().count("source =") == 1


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (PLAN.replace("tries = 2", "trys = 2"), "unknown key plan.'trys'"),
        (PLAN.replace("seeds = [1, 2, 3]", 'seeds = "1"'), "plan.seeds must be an array"),
        (PLAN.replace("seeds = [1, 2, 3]", "seeds = [1, 1]"), "seeds lists a seed twice"),
        (PLAN.replace("mutate_timeout = 10", "mutate_timeout = 0"), "at least 1"),
        (PLAN.replace('"rejected"', '"failed"'), "expected must be one of"),
        (PLAN.replace('name = "calc_minus"', 'name = "calc-positive"'), "a control twice"),
        (PLAN.replace('expected = "rejected"\n', ""), "lacks expected"),
        (PLAN.replace('expected = "rejected"', 'expected = "rejected"\nnote = "x"'),
         "unknown key plan.controls.'note'"),
        (PLAN.replace('expected = "rejected"', 'expected = "rejected"\nsource = "tag"'),
         "source must be one of: module, docstring"),
        (PLAN.replace('units = ["samplepkg.core.calc"]', 'units = ["not a name"]'),
         "is not a dotted name"),
    ],
)  # fmt: skip
def test_a_plan_with_an_odd_value_is_refused_with_its_key(tmp_path, text, said):
    _ui(tmp_path, 'format = 1\nstudy = "study"\n' + text)
    with pytest.raises(ConfigurationError, match=re.escape(said)):
        config.load_ui(tmp_path)


def test_a_plan_without_a_study_directory_is_refused(tmp_path):
    _ui(tmp_path, "format = 1\n" + PLAN)
    with pytest.raises(ConfigurationError, match="a plan needs the study directory"):
        config.load_ui(tmp_path)


REPEAT = PLAN + """
[[plan.repetitions]]
unit = "samplepkg.core.calc"
seed = 1
"""
HEAD = 'format = 1\nstudy = "study"\n'


def test_the_plan_may_name_a_completed_run_that_is_repeated(tmp_path):
    """A protocol can plan one seed a second time. Without the key no page could lead to
    that run, and the plan counted one run too few."""
    _ui(tmp_path, HEAD + REPEAT)
    plan = config.load_ui(tmp_path).plan
    assert plan.repetitions == (("samplepkg.core.calc", 1),)
    assert len(plan.runs) == 3 and plan.planned == 4
    # the interface keeps the key when it writes the file
    config.write_ui(tmp_path, config.UiConfig(study="study", plan=plan))
    assert config.load_ui(tmp_path).plan == plan
    assert "[[plan.repetitions]]" in (tmp_path / "regen/ui.toml").read_text()
    # a plan without the key repeats nothing
    _ui(tmp_path, HEAD + PLAN)
    again = config.load_ui(tmp_path).plan
    assert again.repetitions == () and again.planned == 3


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (REPEAT.replace("seed = 1\n", "seed = 9\n"), "repeats no run of the plan"),
        (REPEAT.replace('unit = "samplepkg.core.calc"\nseed = 1', 'unit = "a.b"\nseed = 1'),
         "repeats no run of the plan"),
        (REPEAT + '\n[[plan.repetitions]]\nunit = "samplepkg.core.calc"\nseed = 1\n',
         "repetitions names a run twice"),
        (REPEAT.replace("seed = 1\n", 'seed = "1"\n'),
         "plan.repetitions.seed must be an integer"),
        (REPEAT.replace("seed = 1\n", ""), "a repetition of plan.repetitions lacks seed"),
        (REPEAT.replace("seed = 1\n", "seed = 1\ntry = 2\n"),
         "unknown key plan.repetitions.'try'"),
        (PLAN.replace("tries = 2\n", "tries = 2\nrepetitions = [1]\n"),
         "plan.repetitions must be an array of tables"),
    ],
)  # fmt: skip
def test_a_repetition_with_an_odd_value_is_refused_with_its_key(tmp_path, text, said):
    _ui(tmp_path, HEAD + text)
    with pytest.raises(ConfigurationError) as caught:
        config.load_ui(tmp_path)
    assert said in str(caught.value)


def test_a_plan_file_holds_the_one_table_and_is_read_as_strictly(tmp_path):
    plan = config.load_plan(REPEAT, "plan.toml")
    _ui(tmp_path, HEAD + REPEAT)
    assert plan == config.load_ui(tmp_path).plan
    for text, said in (
        ("[plan", "plan.toml: invalid TOML"),
        ('study = "x"\n' + PLAN, "plan.toml: unknown key 'study'"),
        ("", "plan.toml: the file holds no table [plan]"),
        (PLAN.replace("tries = 2", "trys = 2"), "plan.toml: unknown key plan.'trys'"),
        (PLAN.replace('expected = "rejected"', 'expected = "no"'),
         "plan.toml: plan: control calc_minus: expected must be one of"),
    ):  # fmt: skip
        with pytest.raises(ConfigurationError) as caught:
            config.load_plan(text, "plan.toml")
        assert said in str(caught.value)


def test_the_words_of_a_plan_say_what_the_protocol_record_states(tmp_path):
    words = config.plan_words(config.load_plan(REPEAT, "plan.toml"))
    assert words == [
        (
            "controls: 2\n"
            "  calc-positive (samplepkg.core.calc): must be accepted\n"
            "  calc_minus (samplepkg.core.calc): must be rejected"
        ),
        "units: samplepkg.core.calc",
        "seeds: 1, 2, 3",
        (
            "runs: 3 runs, one for each unit and seed, and 1 repetition: "
            "samplepkg.core.calc, seed 1"
        ),
        "time limit of the mutation analysis: 10 seconds",
        "attempts of a run: 3",
        "tries of one unit and seed after an aborted run: 2",
        "files of the setup: none",
        "generator: open",
    ]
    open_ = config.plan_words(
        config.load_plan(
            '[plan]\nunits = ["a.b"]\nseeds = [4]\nsetup = ["pytest.log"]\n'
            '[[plan.controls]]\nname = "c"\nunit = "a.b"\nexpected = "rejected"\n'
            'source = "docstring"\n',
            "p",
        )
    )
    assert open_[0].endswith("must be rejected, made from the docstring of the unit")
    assert open_[3] == "runs: 1 run, one for each unit and seed, no repetition"
    assert open_[4:] == [
        "time limit of the mutation analysis: open",
        "attempts of a run: open",
        "tries of one unit and seed after an aborted run: open",
        "files of the setup: pytest.log",
        "generator: open",
    ]


GENERATOR = """
[plan.generator]
model = "qwen4-35b-a3b"
model_sha256 = "%s"
context_length = 32768
template = "qwen4"
reasoning = "off"
""" % ("ab" * 32)


def test_the_plan_may_name_the_generator_of_the_runs(tmp_path):
    """The template and the reasoning mode of the runs stood only in the prose of the
    protocol record, so no page could fill them in or compare them, and a run with the
    default template was recorded as a run of the study (study of 2026-12-11)."""
    _ui(tmp_path, HEAD + PLAN + GENERATOR)
    ui = config.load_ui(tmp_path)
    assert ui.plan.generator == config.Generator(
        "qwen4-35b-a3b", "ab" * 32, 32768, "qwen4", "off"
    )
    config.write_ui(tmp_path, ui)
    assert config.load_ui(tmp_path) == ui
    assert config.load_plan(PLAN + GENERATOR, "p").generator == ui.plan.generator
    assert config.plan_words(ui.plan)[-1] == (
        "generator: model qwen4-35b-a3b, SHA-256 of the model file "
        + "ab" * 32
        + ", context length 32768, template qwen4, reasoning off"
    )
    # a plan without the table leaves the generator open, and so does a table with one key
    assert config.load_plan(PLAN, "p").generator is None
    part = config.load_plan(PLAN + '[plan.generator]\ntemplate = "qwen4"\n', "p")
    assert part.generator == config.Generator(template="qwen4")
    assert config.plan_words(part)[-1] == (
        "generator: model open, SHA-256 of the model file open, context length open, "
        "template qwen4, reasoning open"
    )
    _ui(tmp_path, HEAD + PLAN + '[plan.generator]\ntemplate = "qwen4"\n')
    config.write_ui(tmp_path, config.load_ui(tmp_path))
    assert config.load_ui(tmp_path).plan == part


@pytest.mark.parametrize(
    ("line", "said"),
    [
        (
            'template = "llama"',
            "generator: template must be one of: chatml, mistral, qwen4",
        ),
        ('reasoning = "yes"', "generator: reasoning must be one of: off, on, none"),
        (
            'model_sha256 = "abc"',
            "generator: model_sha256 must be 64 hexadecimal digits",
        ),
        ("context_length = 0", "generator: context_length must be a whole number"),
        ('model = ""', "generator: model must not be empty"),
        ("model = 3", "plan.generator.model must be a string"),
        ("temperature = 0.7", "unknown key plan.generator.'temperature'"),
    ],
)
def test_a_generator_with_an_odd_value_is_refused_with_its_key(line, said):
    with pytest.raises(ConfigurationError) as caught:
        config.load_plan(PLAN + f"[plan.generator]\n{line}\n", "p")
    assert said in str(caught.value)


def test_the_choices_of_the_generator_are_those_of_the_driver():
    from babregen.drivers.local import TEMPLATES

    assert sorted(config.TEMPLATES) == sorted(TEMPLATES)
