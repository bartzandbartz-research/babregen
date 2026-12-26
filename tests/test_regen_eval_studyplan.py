# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.studyplan (regen/units/studyplan.toml).

The strict loading and writing of regen/ui.toml and of the plan in it. They bind to the
public contract and build every file below a temporary directory.
"""

from __future__ import annotations

import re
import tempfile
from dataclasses import replace
from pathlib import Path

import pytest

from babregen import studyplan as config
from babregen._tools import ConfigurationError
from babregen.limits import Limits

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
    assert plan.arms == (("samplepkg.core.calc", "full", ""),)
    assert plan.limits == Limits()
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
    assert (open_.mutate_timeout, open_.attempts, open_.tries) == (None, None, None)
    assert (open_.bundles, open_.limits) == (("full",), Limits())


LIMITS = """
[plan.limits]
failures = 15
runs = 40
hours = 2.5
first_seed = 100
"""


def test_the_plan_names_the_bundles_and_the_limits_of_the_stopping_rule(tmp_path):
    """Decision stopping-rule: a plan holds limits in place of seeds."""
    head = 'format = 1\nstudy = "study"\n'
    two = PLAN.replace("tries = 2", 'tries = 2\nbundles = ["full", "contract"]')
    _ui(tmp_path, head + two + LIMITS)
    ui = config.load_ui(tmp_path)
    assert ui.plan.limits == Limits(15, 40, 2.5, 100)
    assert ui.plan.arms == (
        ("samplepkg.core.calc", "full", ""),
        ("samplepkg.core.calc", "contract", ""),
    )
    config.write_ui(
        tmp_path, config.UiConfig(protocol="p", study="study", plan=ui.plan)
    )
    assert config.load_ui(tmp_path).plan == ui.plan
    written = (tmp_path / "regen" / "ui.toml").read_text()
    assert "[plan.limits]\nfailures = 15\nruns = 40\nhours = 2.5\n" in written
    # a limit that is left out has its default, and hours may be a whole number
    _ui(tmp_path, head + PLAN + "[plan.limits]\nhours = 3\n")
    assert config.load_ui(tmp_path).plan.limits == Limits(hours=3)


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
        (PLAN.replace("tries = 2", 'bundles = "full"'), "plan.bundles must be an array"),
        (PLAN.replace("tries = 2", 'bundles = ["lean"]'), "bundles must name one or more"),
        (PLAN.replace("tries = 2", "bundles = []"), "bundles must name one or more"),
        (PLAN.replace("tries = 2", 'bundles = ["full", "full"]'), "a bundle twice"),
        (PLAN.replace("tries = 2", "seeds = [1]"), "unknown key plan.'seeds'"),
        (PLAN.replace("tries = 2", "repetitions = []"), "unknown key plan.'repetitions'"),
        (PLAN.replace("tries = 2", "setup = []"), "unknown key plan.'setup'"),
        (PLAN + "[plan.limits]\nfailures = 0\n", "limits: failures must be a whole number"),
        (PLAN + "[plan.limits]\nruns = 0\n", "limits: runs must be a whole number"),
        (PLAN + "[plan.limits]\nfirst_seed = -1\n", "limits: first_seed must be"),
        (PLAN + "[plan.limits]\nhours = 0\n", "hours must be positive and finite"),
        (PLAN + "[plan.limits]\nhours = inf\n", "hours must be positive and finite"),
        (PLAN + "[plan.limits]\nruns = 1.5\n", "plan.limits.runs must be an integer"),
        (PLAN + "[plan.limits]\nseeds = 3\n", "unknown key plan.limits.'seeds'"),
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


HEAD = 'format = 1\nstudy = "study"\n'


def read_plan(text: str) -> config.StudyPlan:
    """The plan of a ui.toml that holds the table `text`."""
    with tempfile.TemporaryDirectory() as tmp:
        _ui(Path(tmp), HEAD + text)
        return config.load_ui(Path(tmp)).plan


GENERATOR = """
[plan.generator]
context_length = 65536
max_tokens = 4096
session_timeout = 60

[[plan.models]]
model = "org/model"
model_variant = "org/model@bf16"
model_sha256 = "%s"
""" % ("ab" * 32)


def test_the_plan_may_name_the_generator_of_the_runs(tmp_path):
    """The generator stood only in the prose of the protocol record, so no page could
    fill it in or compare it."""
    _ui(tmp_path, HEAD + PLAN + GENERATOR)
    ui = config.load_ui(tmp_path)
    assert ui.plan.generator == config.Generator(
        context_length=65536, max_tokens=4096, session_timeout=60
    )
    assert ui.plan.models == (config.Model("org/model", "org/model@bf16", "ab" * 32),)
    config.write_ui(tmp_path, ui)
    assert config.load_ui(tmp_path) == ui
    # a plan without the table leaves the generator open, and so does a table with one key
    _ui(tmp_path, HEAD + PLAN)
    assert config.load_ui(tmp_path).plan.generator is None
    _ui(tmp_path, HEAD + PLAN + "[plan.generator]\nmax_tokens = 9\n")
    assert config.load_ui(tmp_path).plan.generator == config.Generator(max_tokens=9)


def test_the_plan_lists_the_models_that_rebuild(tmp_path):
    """One protocol for several models: each unit, bundle and model is one arm."""
    two = '[[plan.models]]\nmodel = "org/one"\n[[plan.models]]\nmodel = "two"\n'
    _ui(tmp_path, HEAD + PLAN + two)
    ui = config.load_ui(tmp_path)
    plan = ui.plan
    assert plan.arms == (
        ("samplepkg.core.calc", "full", "org/one"),
        ("samplepkg.core.calc", "full", "two"),
    )
    assert [plan.label(arm.model) for arm in plan.arms] == ["one", "two"]
    config.write_ui(tmp_path, ui)
    assert config.load_ui(tmp_path) == ui
    # a study of one model needs no name for it
    _ui(tmp_path, HEAD + PLAN + '[[plan.models]]\nmodel = "org/one"\n')
    one = config.load_ui(tmp_path).plan
    assert len(one.arms) == 1 and one.label("org/one") == ""
    for text, said in (
        (two.replace('"two"', '"other/one"'), "a model twice"),
        ('[[plan.models]]\nmodel_variant = "x"\n', "lacks model"),
        ('[[plan.models]]\nmodel = ""\n', "model must not be empty"),
        ('[[plan.models]]\nmodel = 3\n', "plan.models.model must be a string"),
        ('[[plan.models]]\nmodel = "m"\nmodel_sha256 = "abc"\n',
         "64 hexadecimal digits"),
        ('[plan.generator]\nmodel = "m"\n', "unknown key plan.generator.'model'"),
    ):  # fmt: skip
        with pytest.raises(ConfigurationError, match=re.escape(said)):
            read_plan(PLAN + text)
    with pytest.raises(ValueError, match="stand in"):
        config.StudyPlan(generator=config.Generator(model="m"))


@pytest.mark.parametrize(
    ("line", "said"),
    [
        ("context_length = 0", "generator: context_length must be a whole number"),
        ("max_tokens = 0", "generator: max_tokens must be a whole number"),
        ("seed = 1", "unknown key plan.generator.'seed'"),
        ('template = "qwen4"', "unknown key plan.generator.'template'"),
    ],
)
def test_a_generator_with_an_odd_value_is_refused_with_its_key(line, said):
    with pytest.raises(ConfigurationError) as caught:
        read_plan(PLAN + f"[plan.generator]\n{line}\n")
    assert said in str(caught.value)


SAMPLING = """
[plan.generator]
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


def test_a_generator_without_the_sampling_is_written_back_alike(tmp_path):
    _ui(tmp_path, HEAD + PLAN + GENERATOR)
    text = config.dump_ui(config.load_ui(tmp_path))
    for key in ("temperature", "top_p", "top_k", "score_timeout"):
        assert key not in text
    _ui(tmp_path, text)
    ui = config.load_ui(tmp_path)
    generator = ui.plan.generator
    assert (generator.temperature, generator.top_p) == (None, None)
    assert (generator.top_k, generator.score_timeout) == (None, None)
    assert config.dump_ui(ui) == text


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


def test_the_boundaries_of_the_sampling_are_accepted():
    made = config.Generator(temperature=0, top_p=1, top_k=0, score_timeout=0.5)
    assert (made.temperature, made.top_p, made.top_k) == (0, 1, 0)


def test_a_filled_generator_has_the_defaults_of_a_run():
    made = config.Generator(model="m", top_k=40).filled()
    assert (made.max_tokens, made.session_timeout) == (65536, 3600)
    assert (made.temperature, made.top_p, made.top_k) == (0.7, 0.8, 40)
    assert made.score_timeout == 120
    assert (made.model, made.model_sha256, made.context_length) == ("m", "", None)


CHANGES = """
[[plan.changes]]
name = "1-outside"
stale = []

[[plan.changes]]
name = "2-unit"
stale = ["samplepkg.core.calc"]
"""


def test_the_plan_may_name_the_changes_after_the_runs(tmp_path):
    """The walk compares what the records call stale after a change with what the plan
    expects, and a change that names no patch file is refused before the study starts.
    """
    _ui(tmp_path, HEAD + PLAN + CHANGES)
    with pytest.raises(ConfigurationError, match="no file changes/1-outside.patch"):
        config.load_ui(tmp_path)
    for name in ("1-outside", "2-unit"):
        (tmp_path / "changes").mkdir(exist_ok=True)
        (tmp_path / f"changes/{name}.patch").write_text("")
    plan = config.load_ui(tmp_path).plan
    assert plan.changes == (
        config.Change("1-outside", ()),
        config.Change("2-unit", ("samplepkg.core.calc",)),
    )
    assert len(plan.arms) == 1  # a regeneration after a change is no run of the plan
    # the file keeps the key when it is written again
    config.write_ui(tmp_path, config.UiConfig(study="study", plan=plan))
    assert config.load_ui(tmp_path).plan == plan
    assert "[[plan.changes]]" in (tmp_path / "regen/ui.toml").read_text()
    # a plan without the key names no change
    _ui(tmp_path, HEAD + PLAN)
    bare = config.load_ui(tmp_path).plan
    assert bare.changes == ()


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


FOLLOWS = f'\n[plan.follows]\nstudy = "study"\ncommit = "{"0" * 40}"\n'


def test_the_plan_may_name_the_study_that_it_follows(tmp_path):
    _ui(tmp_path, HEAD.replace('"study"', '"study2"') + PLAN + GENERATOR + FOLLOWS)
    ui = config.load_ui(tmp_path)
    assert ui.plan.follows == config.Follows("study", "0" * 40)
    text = config.dump_ui(ui)
    assert FOLLOWS in text
    assert text.index("[plan.follows]") < text.index("[[plan.controls]]")
    (tmp_path / "regen" / "ui.toml").write_text(text)
    assert config.load_ui(tmp_path) == ui and config.dump_ui(ui) == text
    assert read_plan(PLAN).follows is None
    for table, why in (
        ("", "plan.follows lacks study, commit"),
        ('study = "s"', "plan.follows lacks commit"),
        (f'study = "../x"\ncommit = "{"0" * 40}"', "is not the name of a directory"),
        ('study = "s"\ncommit = "abc"', "must be a full commit hash"),
        ('study = "s"\nrun = "x"', "unknown key plan.follows.'run'"),
    ):
        with pytest.raises(ConfigurationError, match=why):
            read_plan(PLAN + f"[plan.follows]\n{table}\n")


def test_a_plan_of_one_machine_names_no_machines(tmp_path):
    ui = config.UiConfig(study="study", plan=config.StudyPlan(units=("a.b",)))
    assert "machine" not in config.dump_ui(ui)
    assert config.is_first_machine(tmp_path, ui.plan)
    four = replace(ui, plan=replace(ui.plan, machines=4))
    config.write_ui(tmp_path, four)
    assert config.load_ui(tmp_path) == four
    assert not config.is_first_machine(tmp_path, four.plan)
    config.set_machine(tmp_path, 5)  # no number of this plan
    assert config.this_machine(tmp_path, four.plan) is None
    config.set_machine(tmp_path, 1)
    assert config.is_first_machine(tmp_path, four.plan)
