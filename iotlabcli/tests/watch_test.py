# -*- coding:utf-8 -*-

# This file is a part of IoT-LAB cli-tools
# Copyright (C) 2015 INRIA (Contact: admin@iot-lab.info)
# Contributor(s) : see AUTHORS file
#
# This software is governed by the CeCILL license under French law
# and abiding by the rules of distribution of free software.  You can  use,
# modify and/ or redistribute the software under the terms of the CeCILL
# license as circulated by CEA, CNRS and INRIA at the following URL
# http://www.cecill.info.
#
# As a counterpart to the access to the source code and  rights to copy,
# modify and redistribute granted by the license, users are provided only
# with a limited warranty  and the software's author,  the holder of the
# economic rights,  and the successive licensors  have only  limited
# liability.
#
# The fact that you are presently reading this means that you have had
# knowledge of the CeCILL license and that you accept its terms.

"""Test the display of an experiment until its end"""

import re
from io import StringIO

import pytest

from iotlabcli.parser import watch
from iotlabcli.tests.terminal_test import experiment_output, http_error
from iotlabcli.tests.views_test import DEPLOYMENT, RUNNING, WAITING, ended

# pylint: disable=redefined-outer-name

EXPERIMENT = "get experiments/421337"
WATCH = "get -p --watch -i 421337"
WAITING_EXPERIMENT = {**WAITING, "id": 421337}


@pytest.fixture
def steps(monkeypatch, api):
    """Answers of the API at each step, on a terminal that can be redrawn.
    An exception is raised by the API, KeyboardInterrupt by the wait"""
    monkeypatch.setenv("TERM", "xterm")
    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setenv("LINES", "40")
    answers = []
    waited = []

    def sleep(seconds):
        waited.append(seconds)
        answers.pop(0)
        if answers[0] is KeyboardInterrupt:
            raise KeyboardInterrupt
        api.answers[EXPERIMENT] = answers[0]

    monkeypatch.setattr(watch.time, "sleep", sleep)

    def start(*new):
        answers.extend(new)
        api.answers[EXPERIMENT] = answers[0]
        return waited

    return start


def displays(command=WATCH):
    """Each drawing of the experiment, without escape sequences: a note and
    the experiment, the experiment alone at the end"""
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", experiment_output(command))
    drawing = r"(?=Updated at|No answer of)|(?<!leave\n\n)(?=Experiment)"
    return [part for part in re.split(drawing, text) if "Experiment" in part]


def states(shown):
    """State of the experiment in each drawing"""
    return [re.search(r"Experiment 421337.* (\w+)\n", part)[1] for part in shown]


def test_watch_until_the_end(steps, api):
    """The experiment is drawn at each answer, its deployment asked once"""
    waited = steps(WAITING_EXPERIMENT, RUNNING, RUNNING, ended())
    shown = displays()
    assert states(shown) == ["Waiting", "Running", "Running", "Terminated"]
    assert "expected to start at" in shown[0]
    assert "Ctrl-C to leave" in shown[1]
    assert "11 success, 1 failed" in shown[1]
    assert "Ctrl-C to leave" not in shown[-1]
    assert waited == [5, 5, 5]
    assert api.requests.count(EXPERIMENT) == 4
    assert api.requests.count(f"{EXPERIMENT}/deployment") == 1


def test_watch_an_ended_experiment(steps):
    """Shown once"""
    waited = steps(ended("Stopped"))
    shown = displays()
    assert len(shown) == 1
    assert "Experiment 421337  rpl-convergence  Stopped" in shown[0]
    assert not waited


def test_watch_left(steps):
    """Ctrl-C leaves the display: the last state, the experiment goes on"""
    steps(RUNNING, KeyboardInterrupt)
    *_, last, sentence = displays()
    assert "Experiment 421337  rpl-convergence  Running" in last
    assert "Ctrl-C to leave" not in last
    assert sentence == "Experiment 421337 goes on\n"


def test_watch_left_without_answer(steps):
    """Ctrl-C while the API does not answer: the state is an old one"""
    steps(RUNNING, RuntimeError("connection"), KeyboardInterrupt)
    sentence = re.sub(r"\d\d:\d\d:\d\d", "HOUR", displays()[-1])
    expected = "Experiment 421337 was Running at HOUR, no answer of the API since\n"
    assert sentence == expected


def test_watch_in_a_small_terminal(steps, monkeypatch):
    """The state of the display is seen when the experiment is cut"""
    monkeypatch.setenv("LINES", "6")
    steps(RUNNING, RuntimeError("connection"), ended())
    text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", experiment_output(WATCH))
    assert "Ctrl-C to leave" in text
    assert "No answer of the API" in text


def test_watch_cursor(steps):
    """The cursor is not hidden: a display stopped by Ctrl-Z or a signal does
    not leave a terminal without it"""
    steps(RUNNING, ended())
    shown = experiment_output(WATCH)
    before = shown[: shown.index("Updated at")]
    assert before.rindex("\x1b[?25h") > before.rindex("\x1b[?25l")


def test_watch_timeout(steps, api):
    """An API that never answers does not block the display"""
    steps(ended())
    displays()
    assert api.timeouts == {watch.TIMEOUT}


@pytest.mark.parametrize(
    "answer", ({"state": "Running"}, {}, ["a"], ValueError("html"))
)
def test_watch_unknown_answer(steps, capsys, answer):
    """An answer that is not an experiment: an error at first, then no answer"""
    steps(answer)
    with pytest.raises(SystemExit) as exit_err:
        experiment_output(WATCH)
    assert exit_err.value.code == 1
    assert "Unknown answer of the API" in capsys.readouterr().err


def test_watch_unknown_answer_later(steps):
    """The page of a proxy while the API restarts"""
    steps(RUNNING, ValueError("html"), ended())
    shown = displays()
    assert states(shown) == ["Running", "Running", "Terminated"]
    assert "No answer of the API" in shown[1]


@pytest.mark.parametrize("error", (RuntimeError("connection"), http_error(502)))
def test_watch_api_failure(steps, error):
    """An API that does not answer is shown and asked again"""
    steps(RUNNING, error, ended())
    shown = displays()
    assert states(shown) == ["Running", "Running", "Terminated"]
    assert "No answer of the API" in shown[1]
    assert "No answer of the API" not in shown[2]


def test_watch_refused_by_the_api(steps, capsys):
    """An error of the request ends the display"""
    steps(RUNNING, http_error(403))
    with pytest.raises(SystemExit):
        experiment_output(WATCH)
    assert "403" in capsys.readouterr().err


def test_watch_current_experiment(steps, api, monkeypatch):
    """Without -i, the experiment running or about to start"""
    monkeypatch.setattr(
        "iotlabcli.helpers.exps_by_states_dict",
        lambda _, states: {"Waiting": [421337]} if "Waiting" in states else {},
    )
    steps(WAITING_EXPERIMENT, ended("Stopped", start_date="1970-01-01T00:00:00Z"))
    assert "never started" in displays("get -p --watch")[-1]
    assert api.requests == [EXPERIMENT, EXPERIMENT]


@pytest.mark.parametrize(
    "command, stdout",
    (
        (WATCH, StringIO()),
        (f"{WATCH} --json", None),
        (f"--jmespath state {WATCH}", None),
    ),
    ids=["pipe", "json", "jmespath"],
)
def test_watch_needs_a_terminal(api, steps, capsys, command, stdout):
    """No display for a script"""
    steps(RUNNING)
    with pytest.raises(SystemExit) as exit_err:
        experiment_output(command, stdout)
    assert exit_err.value.code == 2
    assert "--watch needs a terminal" in capsys.readouterr().err
    assert not api.requests


def test_watch_on_a_dumb_terminal(api, capsys):
    """The terminal of the api fixture can't be redrawn"""
    with pytest.raises(SystemExit):
        experiment_output(WATCH)
    assert "--watch needs a terminal" in capsys.readouterr().err
    assert not api.requests


@pytest.mark.parametrize("stdout", (None, StringIO()), ids=["cell", "variable"])
def test_watch_in_a_notebook(api, steps, capsys, monkeypatch, stdout):
    """A notebook cell is a terminal that is not redrawn: each drawing would be
    added to the others"""
    steps(RUNNING, ended())
    monkeypatch.setenv("TERM", "xterm-color")
    monkeypatch.setenv("GIT_PAGER", "cat")
    with pytest.raises(SystemExit) as exit_err:
        experiment_output(WATCH, stdout)
    assert exit_err.value.code == 2
    error = capsys.readouterr().err
    assert "--watch needs a terminal, not a notebook cell" in error
    assert "File > New > Terminal" in error
    assert not api.requests


@pytest.mark.parametrize("term, pager", (("xterm-color", None), ("xterm", "cat")))
def test_watch_on_a_terminal_as_a_notebook(steps, monkeypatch, term, pager):
    """A real terminal can have one of the variables of a notebook"""
    steps(RUNNING, ended())
    monkeypatch.setenv("TERM", term)
    monkeypatch.delenv("GIT_PAGER", raising=False)
    if pager:
        monkeypatch.setenv("GIT_PAGER", pager)
    assert states(displays()) == ["Running", "Terminated"]


def test_watch_of_an_experiment_only(api, capsys):
    """--watch goes with -p"""
    with pytest.raises(SystemExit):
        experiment_output("get -l --watch")
    assert "--watch goes with -p/--print" in capsys.readouterr().err
    assert not api.requests


def test_deployment(api):
    """The nodes per result, None when they are not known"""
    client = type("Client", (), {"get_experiment_info": lambda _, *args: DEPLOYMENT})
    assert watch.deployment(client(), RUNNING) == DEPLOYMENT
    assert watch.deployment(client(), WAITING) is None
    assert watch.deployment(client(), {}) is None
    assert not api.requests
