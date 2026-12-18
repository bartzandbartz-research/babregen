# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Durable evaluations of the unit `profiles`: only its public surface is used."""

from __future__ import annotations

from pathlib import Path

import pytest

from babregen._tools import ConfigurationError
from babregen.profiles import (
    DEFAULTS,
    PROFILES_FILE,
    REQUIRED,
    Profile,
    choose_profile,
    fill_options,
    load_profiles,
    profile_text,
)
from babregen.studyplan import Generator

pytestmark = pytest.mark.regen

SHA = "ab" * 32
SMALL = f'[small]\nmodel = "m"\nmodel_sha256 = "{SHA}"\ncontext_length = 8192\nprotocol = "p"\n'


def project(tmp_path: Path, text: str) -> Path:
    (tmp_path / "regen").mkdir(exist_ok=True)
    (tmp_path / PROFILES_FILE).write_text(text, encoding="utf-8")
    return tmp_path


def test_a_profile_is_a_table_with_the_keys_of_a_generator_and_a_protocol(tmp_path):
    assert load_profiles(tmp_path) == {}
    text = (
        SMALL + 'template = "qwen4"\ntop_k = 40\nendpoint = "http://127.0.0.1:8080"\n'
    )
    profiles = load_profiles(project(tmp_path, text + '\n[big]\nmodel = "b"\n'))
    assert list(profiles) == ["small", "big"]
    small = profiles["small"]
    assert small.name == "small" and small.protocol == "p"
    assert small.generator == Generator(
        model="m", model_sha256=SHA, context_length=8192, template="qwen4", top_k=40
    )
    assert small.values() == {
        "model": "m",
        "model_sha256": SHA,
        "context_length": 8192,
        "template": "qwen4",
        "top_k": 40,
        "protocol": "p",
        "endpoint": "http://127.0.0.1:8080",
    }
    assert profiles["big"].values() == {"model": "b"}


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ('[small]\nmodle = "m"\n', "small.modle"),
        ("[small]\ncontext_length = 0\n", "context_length"),
        ('[small]\ntemplate = "nope"\n', "template"),
        ("[small]\nprotocol = 3\n", "small.protocol"),
        ('small = "m"\n', "'small' must be a table"),
        ("[small\n", "models.toml"),
    ],
)
def test_an_unknown_key_or_a_wrong_value_names_the_file_and_the_key(
    tmp_path, text, named
):
    with pytest.raises(ConfigurationError) as caught:
        load_profiles(project(tmp_path, text))
    assert named in str(caught.value) and "models.toml" in str(caught.value)


def test_profile_text_is_read_back(tmp_path):
    profile = Profile(
        "small",
        Generator(model="m", model_sha256=SHA, context_length=8192, top_p=0.8),
        "p",
        "http://127.0.0.1:8080",
    )
    text = profile_text(profile)
    assert text.startswith("[small]\n") and text.endswith("\n")
    assert load_profiles(project(tmp_path, text)) == {"small": profile}


def test_the_only_profile_is_chosen_and_several_need_a_name(tmp_path):
    assert choose_profile(tmp_path, None) is None
    with pytest.raises(ConfigurationError, match="the profiles are: none"):
        choose_profile(tmp_path, "small")
    project(tmp_path, SMALL)
    assert choose_profile(tmp_path, None).name == "small"
    assert choose_profile(tmp_path, "small").name == "small"
    project(tmp_path, SMALL + '\n[big]\nmodel = "b"\n')
    assert choose_profile(tmp_path, "big").name == "big"
    with pytest.raises(ConfigurationError, match="--profile: small, big"):
        choose_profile(tmp_path, None)
    with pytest.raises(ConfigurationError, match="no profile 'tiny'.*small, big"):
        choose_profile(tmp_path, "tiny")


def test_the_command_line_wins_over_the_profile_and_the_profile_over_the_default():
    profile = Profile(
        "small",
        Generator(
            model="m",
            model_sha256=SHA,
            context_length=8192,
            top_k=40,
            score_timeout=30.0,
        ),
        "p",
    )
    given = {
        "model": None,
        "top_k": None,
        "temperature": 0.1,
        "seed": 7,
        "score_timeout": None,
    }
    filled = fill_options(given, profile)
    assert filled["model"] == "m" and filled["model_sha256"] == SHA
    assert filled["context_length"] == 8192 and filled["protocol"] == "p"
    assert filled["top_k"] == 40  # the profile, not the default 20
    assert filled["temperature"] == 0.1  # the command line
    assert filled["top_p"] == DEFAULTS["top_p"] and filled["template"] == "chatml"
    assert filled["endpoint"] == DEFAULTS["endpoint"]
    assert filled["seed"] == 7 and filled["score_timeout"] == 30.0
    assert fill_options({"model": "other"}, profile)["model"] == "other"
    assert given["model"] is None  # the input is not changed


def test_a_required_option_that_nothing_gives_is_named():
    assert REQUIRED == ("model", "model_sha256", "context_length", "protocol")
    with pytest.raises(ConfigurationError) as caught:
        fill_options({"model": "m"}, None)
    message = str(caught.value)
    assert "--model-sha256, --context-length, --protocol" in message
    assert "--model," not in message and PROFILES_FILE in message
    with pytest.raises(ConfigurationError, match="the profile 'x' leaves them open"):
        fill_options({}, Profile("x", Generator(model="m")))
    complete = {"model": "m", "model_sha256": SHA, "context_length": 1, "protocol": "p"}
    assert fill_options(complete, None)["reasoning"] == "off"
