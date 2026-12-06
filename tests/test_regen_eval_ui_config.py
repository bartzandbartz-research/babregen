# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit babregen.ui.config (regen/units/ui.config.toml).

The strict loading and writing of regen/ui.toml and machine.toml. They bind to the
public contract and build every file below a temporary directory.
"""

from __future__ import annotations

import re
import stat

import pytest

from babregen._tools import ConfigurationError
from babregen.ui import config

SHA = "ab" * 32

pytestmark = pytest.mark.regen


def test_a_missing_file_gives_the_defaults(tmp_path):
    assert config.load_ui(tmp_path) == config.UiConfig()
    assert config.load_machine(tmp_path) == config.MachineConfig()
    assert config.MachineConfig().effective_port == config.DEFAULT_PORT == 8765


def test_ui_toml_round_trips(tmp_path):
    chosen = config.UiConfig(("samplepkg", "samplepkg.core"), "my-protocol")
    path = config.write_ui(tmp_path, chosen)
    assert path == tmp_path / "regen" / "ui.toml"
    assert path.read_text().splitlines()[1] == "format = 1"
    assert config.load_ui(tmp_path) == chosen


def test_machine_toml_round_trips_and_is_private(tmp_path):
    chosen = config.MachineConfig(
        9000,
        config.LocalOptions(
            "qwen/qwen3-coder-30b", SHA, 32768, "http://127.0.0.1:1234"
        ),
    )
    path = config.write_machine(tmp_path, chosen)
    assert config.load_machine(tmp_path) == chosen
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not list(tmp_path.glob(".*.tmp"))


def test_unset_keys_are_left_out(tmp_path):
    config.write_machine(tmp_path, config.MachineConfig())
    assert (tmp_path / "machine.toml").read_text() == "format = 1\n"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = 1\nport = 1\nsurprise = 2\n", "unknown key 'surprise'"),
        ("format = 1\n[local]\nmodle = 'x'\n", "unknown key local.'modle'"),
        ("port = 8765\n", "format must be 1"),
        ("format = 2\n", "format must be 1"),
        ("format = 1\nport = '80'\n", "port must be an integer"),
        ("format = 1\nport = true\n", "port must be an integer"),
        ("format = 1\nport = 70000\n", "port must be a number from 1 to 65535"),
        ("format = 1\n[local]\nmodel_sha256 = 'abc'\n", "64 hexadecimal digits"),
        ("format = 1\n[local]\ncontext_length = 0\n", "positive integer"),
        ("format = 1\n[local]\nendpoint = 'http://example.org'\n", "of this machine"),
        ("format = 1\n[local]\nendpoint = 'file:///x'\n", "of this machine"),
        ("format = 1\nport = \n", "invalid TOML"),
    ],
)
def test_machine_toml_is_strict_and_names_the_file(tmp_path, text, message):
    (tmp_path / "machine.toml").write_text(text)
    with pytest.raises(ConfigurationError) as caught:
        config.load_machine(tmp_path)
    assert str(tmp_path / "machine.toml") in str(caught.value)
    assert message in str(caught.value)


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("format = 1\nprojects = []\n", "unknown key 'projects'"),
        ("format = 1\npilots = 'a'\n", "pilots must be an array"),
        ("format = 1\npilots = [1]\n", "array of strings"),
        ("format = 1\npilots = ['a/b']\n", "not a dotted package name"),
        ("format = 1\npilots = ['a', 'a']\n", "twice"),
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


def test_the_settings_form_means_not_set_by_an_empty_field():
    fields = {"port": "", "model": " m ", "context_length": "4096", "endpoint": ""}
    machine = config.machine_from_fields(fields)
    assert machine.port is None
    assert machine.local == config.LocalOptions("m", None, 4096, None)


@pytest.mark.parametrize(
    "fields",
    [{"port": "abc"}, {"port": "0"}, {"port": "-1"}, {"context_length": "1.5"}],
)
def test_the_settings_form_refuses_a_value_that_is_not_in_range(fields):
    with pytest.raises(ConfigurationError):
        config.machine_from_fields(fields)


def test_a_model_that_starts_with_a_dash_is_refused_because_it_becomes_an_argument():
    with pytest.raises(ValueError, match="must not start with a dash"):
        config.LocalOptions(model="--help")
    assert config.LocalOptions(model="qwen/x").model == "qwen/x"


def _choices(option: str) -> tuple[str, ...]:
    """The values that the command line takes for an option of ``local``."""
    from babregen.cli import build_parser

    (commands,) = [a for a in build_parser()._actions if a.dest == "command"]
    (found,) = [a for a in commands.choices["local"]._actions if a.dest == option]
    return tuple(found.choices)


def test_the_template_and_the_reasoning_are_values_of_the_command_line(tmp_path):
    assert sorted(config.TEMPLATES) == sorted(_choices("template"))
    assert sorted(config.REASONING) == sorted(_choices("reasoning"))
    chosen = config.MachineConfig(
        None, config.LocalOptions("m", SHA, 4096, None, "qwen4", "off")
    )
    path = config.write_machine(tmp_path, chosen)
    assert 'template = "qwen4"' in path.read_text()
    assert config.load_machine(tmp_path) == chosen
    form = config.machine_from_fields({"template": " mistral ", "reasoning": "none"})
    assert (form.local.template, form.local.reasoning) == ("mistral", "none")
    assert config.machine_from_fields({"template": ""}).local.template is None
    for fields, word in (
        ({"template": "gpt"}, "template"),
        ({"reasoning": "yes"}, "reasoning"),
    ):
        with pytest.raises(ConfigurationError, match=f"{word} must be one of"):
            config.machine_from_fields(fields)
    path.write_text('format = 1\n[local]\ntemplate = "gpt"\n')
    with pytest.raises(ConfigurationError, match="template must be one of: chatml"):
        config.load_machine(tmp_path)


def test_the_study_is_a_name_below_regen_runs_and_is_left_out_if_not_set(tmp_path):
    assert config.UiConfig().study_dir == ""
    plain = config.write_ui(tmp_path, config.UiConfig(("samplepkg",))).read_text()
    assert "study" not in plain
    chosen = config.UiConfig(("samplepkg",), "my-protocol", "study-2")
    path = config.write_ui(tmp_path, chosen)
    assert 'study = "study-2"' in path.read_text()
    assert config.load_ui(tmp_path) == chosen
    assert chosen.study_dir == "regen/runs/study-2"
    for name in ("a/b", "../x", ".hidden", "-x", "with space", *config.RESERVED):
        path.write_text(f'format = 1\npilots = []\nstudy = "{name}"\n')
        with pytest.raises(ConfigurationError) as caught:
            config.load_ui(tmp_path)
        assert str(path) in str(caught.value) and "study directory" in str(caught.value)
    path.write_text("format = 1\npilots = []\nstudy = 1\n")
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
    head = 'format = 1\npilots = ["samplepkg.core"]\nstudy = "study"\n'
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
    # the interface writes the file when the pilots change: the plan is kept
    config.write_ui(
        tmp_path, config.UiConfig(("samplepkg.app",), ui.protocol, ui.study, plan)
    )
    again = config.load_ui(tmp_path)
    assert again.plan == plan and again.pilots == ("samplepkg.app",)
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
    head = 'format = 1\npilots = ["samplepkg.core"]\nstudy = "study"\n'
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
    head = 'format = 1\npilots = ["samplepkg.core"]\nstudy = "study"\n'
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
    _ui(tmp_path, 'format = 1\npilots = []\nstudy = "study"\n' + text)
    with pytest.raises(ConfigurationError, match=re.escape(said)):
        config.load_ui(tmp_path)


def test_a_plan_without_a_study_directory_is_refused(tmp_path):
    _ui(tmp_path, "format = 1\npilots = []\n" + PLAN)
    with pytest.raises(ConfigurationError, match="a plan needs the study directory"):
        config.load_ui(tmp_path)


REPEAT = PLAN + """
[[plan.repetitions]]
unit = "samplepkg.core.calc"
seed = 1
"""
HEAD = 'format = 1\npilots = []\nstudy = "study"\n'


def test_the_plan_may_name_a_completed_run_that_is_repeated(tmp_path):
    """A protocol can plan one seed a second time. Without the key no page could lead to
    that run, and the plan counted one run too few."""
    _ui(tmp_path, HEAD + REPEAT)
    plan = config.load_ui(tmp_path).plan
    assert plan.repetitions == (("samplepkg.core.calc", 1),)
    assert len(plan.runs) == 3 and plan.planned == 4
    # the interface keeps the key when it writes the file
    config.write_ui(
        tmp_path, config.UiConfig(("samplepkg.app",), study="study", plan=plan)
    )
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
    ]
