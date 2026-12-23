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
        ("seed = 1", "unknown key plan.generator.'seed'"),
    ],
)
def test_a_generator_with_an_odd_value_is_refused_with_its_key(line, said):
    with pytest.raises(ConfigurationError) as caught:
        config.load_plan(PLAN + f"[plan.generator]\n{line}\n", "p")
    assert said in str(caught.value)


def test_the_choices_of_the_generator_are_those_of_the_driver():
    from babregen.drivers.local import TEMPLATES

    assert sorted(config.TEMPLATES) == sorted(TEMPLATES)


SAMPLING = """
[plan.generator]
model = "qwen4-35b-a3b"
template = "qwen4"
reasoning = "off"
temperature = 0.7
top_p = 0.8
top_k = 20
score_timeout = 120
"""


def test_the_generator_may_name_the_sampling_and_the_scoring_time_limit(tmp_path):
    """The sampling of clause (6) stood only in the prose of the protocol record, so a tool
    that starts runs from the plan relied on the defaults of local matching it."""
    _ui(tmp_path, HEAD + PLAN + SAMPLING)
    path = tmp_path / "regen" / "ui.toml"
    ui = config.load_ui(tmp_path)
    made = ui.plan.generator
    assert (made.temperature, made.top_p, made.top_k, made.score_timeout) == (
        0.7,
        0.8,
        20,
        120,
    )
    # what is written reads back to the same value and to the same text
    config.write_ui(tmp_path, ui)
    assert config.load_ui(tmp_path) == ui
    again = config.dump_ui(ui)
    path.write_text(again)
    assert config.dump_ui(config.load_ui(tmp_path)) == again
    assert again.count("temperature = 0.7") == 1
    assert "score_timeout = 120\n" in again


def test_a_generator_without_the_sampling_is_read_as_before_and_written_back_alike(
    tmp_path,
):
    text = config.dump_ui(
        config.UiConfig(
            study="study",
            plan=config.load_plan(PLAN + GENERATOR, "p"),
        )
    )
    for key in ("temperature", "top_p", "top_k", "score_timeout"):
        assert key not in text
    _ui(tmp_path, text)
    ui = config.load_ui(tmp_path)
    generator = ui.plan.generator
    assert (generator.temperature, generator.top_p) == (None, None)
    assert (generator.top_k, generator.score_timeout) == (None, None)
    assert config.dump_ui(ui) == text
    assert "temperature" not in " ".join(config.plan_words(ui.plan))


@pytest.mark.parametrize(
    "line",
    [
        "temperature = -0.1",
        "temperature = nan",
        "temperature = inf",
        'temperature = "hot"',
        "temperature = true",
        "top_p = 0",
        "top_p = 1.5",
        "top_p = nan",
        "top_p = false",
        'top_p = "0.8"',
        "top_k = -1",
        "top_k = 2.5",
        "top_k = true",
        'top_k = "20"',
        "score_timeout = 0",
        "score_timeout = -5",
        "score_timeout = inf",
        "score_timeout = nan",
        "score_timeout = true",
        'score_timeout = "120"',
    ],
)
def test_a_sampling_value_out_of_range_or_of_a_wrong_type_is_refused_with_its_key(
    tmp_path, line
):
    key = line.split(" = ")[0]
    _ui(tmp_path, HEAD + PLAN + f"[plan.generator]\n{line}\n")
    with pytest.raises(ConfigurationError) as caught:
        config.load_ui(tmp_path)
    message = str(caught.value)
    assert str(tmp_path / "regen" / "ui.toml") in message
    assert key in message
    with pytest.raises(ConfigurationError) as caught:
        config.load_plan(PLAN + f"[plan.generator]\n{line}\n", "p")
    assert key in str(caught.value)


def test_the_boundaries_of_the_sampling_are_accepted():
    made = config.Generator(temperature=0, top_p=1, top_k=0, score_timeout=0.5)
    assert (made.temperature, made.top_p, made.top_k) == (0, 1, 0)


def test_the_words_of_a_plan_say_the_sampling_that_is_set():
    plan = config.load_plan(PLAN + SAMPLING, "p")
    assert config.plan_words(plan)[-1] == (
        "generator: model qwen4-35b-a3b, SHA-256 of the model file open, context length "
        "open, template qwen4, reasoning off, temperature 0.7, top-p 0.8, top-k 20, "
        "time limit of a scoring call 120 seconds"
    )
    part = config.load_plan(PLAN + "[plan.generator]\ntop_k = 0\n", "p")
    assert config.plan_words(part)[-1].endswith("reasoning open, top-k 0")


def _local_parser():
    import argparse

    from babregen.cli import build_parser

    parser = build_parser()
    (sub,) = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    return sub.choices["run"]


@pytest.mark.parametrize("sampling", [True, False])
def test_the_options_of_a_generator_are_accepted_by_local(sampling):
    extra = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "score_timeout": 120}
    made = config.Generator(
        "qwen4-35b-a3b", "ab" * 32, 32768, "qwen4", "off", **(extra if sampling else {})
    )
    options = made.options()
    assert options[:10] == [
        "--model",
        "qwen4-35b-a3b",
        "--model-sha256",
        "ab" * 32,
        "--context-length",
        "32768",
        "--template",
        "qwen4",
        "--reasoning",
        "off",
    ]
    assert (len(options) == 18) is sampling
    args = _local_parser().parse_args(["unit", "--protocol", "p", *options])
    assert args.model == "qwen4-35b-a3b"
    assert (args.model_sha256, args.context_length) == ("ab" * 32, 32768)
    assert (args.template, args.reasoning) == ("qwen4", "off")
    if sampling:
        assert (args.temperature, args.top_p, args.top_k) == (0.7, 0.8, 20)
        assert args.score_timeout == 120
    assert config.Generator().options() == []


CHANGES = """
[[plan.changes]]
name = "1-outside"
stale = []

[[plan.changes]]
name = "2-unit"
stale = ["samplepkg.core.calc"]
"""


def test_the_plan_may_name_the_changes_after_the_runs(tmp_path):
    """The report compares what `babregen stale` names after a change with what the
    protocol expects. Without the key the expectation is prose that no step can read."""
    _ui(tmp_path, HEAD + PLAN + CHANGES)
    plan = config.load_ui(tmp_path).plan
    assert plan.changes == (
        config.Change("1-outside", ()),
        config.Change("2-unit", ("samplepkg.core.calc",)),
    )
    assert plan.planned == 3  # a regeneration after a change is no run of the plan
    assert config.plan_words(plan)[-1] == (
        "changes after the runs: 2: 1-outside makes no unit stale; 2-unit makes "
        "samplepkg.core.calc stale"
    )
    # the file keeps the key when it is written again
    config.write_ui(tmp_path, config.UiConfig(study="study", plan=plan))
    assert config.load_ui(tmp_path).plan == plan
    assert "[[plan.changes]]" in (tmp_path / "regen/ui.toml").read_text()
    # a plan without the key names no change and says nothing about one
    _ui(tmp_path, HEAD + PLAN)
    bare = config.load_ui(tmp_path).plan
    assert bare.changes == () and not config.plan_words(bare)[-1].startswith("changes")


@pytest.mark.parametrize(
    ("text", "said"),
    [
        (CHANGES.replace('"samplepkg.core.calc"', '"a.b"'), "a.b is no unit of the plan"),
        (CHANGES.replace('"2-unit"', '"1-outside"'), "changes names a change twice"),
        (CHANGES.replace('"2-unit"', '"../x"'), "is not the name of a directory"),
        (CHANGES.replace("stale = []\n", ""), "a change of plan.changes lacks stale"),
        (CHANGES.replace("stale = []", 'stale = "none"'),
         "plan.changes.stale must be an array"),
        (CHANGES.replace("stale = []", "stale = []\nseed = 1"),
         "unknown key plan.changes.'seed'"),
        ("changes = [1]\n", "plan.changes must be an array of tables"),
    ],
)  # fmt: skip
def test_a_change_with_an_odd_value_is_refused_with_its_key(tmp_path, text, said):
    _ui(
        tmp_path,
        HEAD
        + PLAN.replace(
            "tries = 2\n",
            "tries = 2\n" + text if text.startswith("changes") else "tries = 2\n",
        )
        + ("" if text.startswith("changes") else text),
    )
    with pytest.raises(ConfigurationError) as caught:
        config.load_ui(tmp_path)
    assert said in str(caught.value)


FOLLOWS = '\n[plan.follows]\nstudy = "study"\nimprove = "study-improve"\n'


def test_the_plan_may_name_the_study_that_it_follows(tmp_path):
    _ui(tmp_path, HEAD.replace('"study"', '"study2"') + PLAN + GENERATOR + FOLLOWS)
    ui = config.load_ui(tmp_path)
    assert ui.plan.follows == config.Follows("study", "study-improve")
    assert (
        "follows: the study regen/runs/study, after the suggestions of "
        "regen/runs/study-improve"
    ) in config.plan_words(ui.plan)
    text = config.dump_ui(ui)
    assert '[plan.follows]\nstudy = "study"\nimprove = "study-improve"\n' in text
    assert text.index("[plan.follows]") < text.index("[[plan.controls]]")
    (tmp_path / "regen" / "ui.toml").write_text(text)
    assert config.load_ui(tmp_path) == ui and config.dump_ui(ui) == text
    alone = config.load_plan(PLAN + '[plan.follows]\nstudy = "study"\n', "p")
    assert alone.follows == config.Follows("study")
    assert "improve" not in config.dump_ui(config.UiConfig(study="s2", plan=alone))
    assert config.load_plan(PLAN, "p").follows is None
    for table, why in (
        ('improve = "x"', "plan.follows lacks study"),
        ('study = "../x"', "is not the name of a directory below regen/runs/"),
        ('study = "s"\nrun = "x"', "unknown key plan.follows.'run'"),
    ):
        with pytest.raises(ConfigurationError, match=why):
            config.load_plan(PLAN + f"[plan.follows]\n{table}\n", "p")
