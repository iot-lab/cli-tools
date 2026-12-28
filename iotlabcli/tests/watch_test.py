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

"""Test the displays of an experiment that changes: get --watch and wait"""

import contextlib
import os
import re
from io import StringIO

import pytest

from iotlabcli.parser import views, watch
from iotlabcli.tests.my_mock import TtyStringIO
from iotlabcli.tests.terminal_test import experiment_output, http_error
from iotlabcli.tests.views_test import (
    ASCII,
    DEPLOYMENT,
    NOT_SET,
    RUNNING,
    WAITING,
    ended,
    lines,
)

# pylint: disable=redefined-outer-name

EXPERIMENT = "get experiments/421337"
WATCH = "get -p --watch -i 421337"
WAIT = "wait -i 421337"
WAITING_EXPERIMENT = {**WAITING, "id": 421337}
LAUNCHING = {**WAITING_EXPERIMENT, "state": "Launching"}
# a moment later, OAR has chosen the nodes
LAUNCHED = {**RUNNING, "state": "Launching", "start_date": NOT_SET}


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


def wait_output(command=WAIT, code=0, stdout=None):
    """What wait writes on a terminal, without escape sequences, and its exit
    status is checked"""
    stdout = stdout or TtyStringIO()
    status = 0
    try:
        experiment_output(command, stdout)
    except SystemExit as err:
        status = err.code
    assert status == code
    return re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", stdout.getvalue())


def wait_drawings(command=WAIT, code=0, stdout=None):
    """Lines of each different drawing: the spinner is a *, the time spent is
    removed"""
    drawings = []
    for drawing in wait_output(command, code, stdout).split("\r"):
        shown = [line.rstrip() for line in drawing.translate(ASCII).splitlines()]
        shown[0] = re.sub(r"^\S (Experiment.*)  \d+ s$", r"* \1", shown[0])
        shown = [re.sub(r" at \d[-\d: ]+\d", " at HOUR", line) for line in shown]
        if shown not in drawings[-1:]:
            drawings.append(shown)
    return drawings


def wait_states(command=WAIT, code=0, stdout=None):
    """The first line of each drawing, without the nodes"""
    return [drawing[0] for drawing in wait_drawings(command, code, stdout)]


def test_wait_until_running(steps, api, capsys):
    """One line drawn again at each answer, then the last state"""
    waited = steps(WAITING_EXPERIMENT, LAUNCHING, RUNNING)
    assert wait_states() == [
        "* Experiment 421337",
        "* Experiment 421337  Waiting, expected to start at HOUR",
        "* Experiment 421337  Launching",
        "* Experiment 421337  Running, ends at HOUR",
        "Experiment 421337  Running, ends at HOUR",
    ]
    assert not capsys.readouterr().err
    assert waited == [5, 5]
    assert api.requests == [EXPERIMENT] * 3 + [f"{EXPERIMENT}/deployment"]


def test_wait_nodes(steps):
    """The nodes are shown as soon as OAR has chosen them, the result of their
    deployment when the experiment runs"""
    steps(WAITING_EXPERIMENT, LAUNCHING, LAUNCHED, RUNNING)
    nodes = [drawing[1:] for drawing in wait_drawings()]
    assert nodes[:3] == [[], [], []]
    assert nodes[3] == ["", *lines(views.launched_nodes(RUNNING))]
    assert nodes[-1] == ["", *lines(views.launched_nodes(RUNNING, DEPLOYMENT))]
    assert "failed" in "".join(nodes[-1])


def test_wait_nodes_without_deployment(steps, api):
    """An API that does not give the deployment"""
    api.answers[f"{EXPERIMENT}/deployment"] = http_error(500)
    steps(RUNNING)
    assert wait_drawings()[-1][1:] == ["", *lines(views.launched_nodes(RUNNING))]


@pytest.mark.parametrize(
    "command, stdout",
    ((WAIT, StringIO()), (f"{WAIT} --json", TtyStringIO())),
    ids=["pipe", "json"],
)
def test_wait_in_a_script(steps, api, capsys, command, stdout):
    """The state in JSON, and the sentence of always"""
    steps(WAITING_EXPERIMENT, RUNNING)
    assert wait_output(command, stdout=stdout) == '"Running"\n'
    expected = "Waiting that experiment 421337 gets in state Running\n"
    assert capsys.readouterr().err == expected
    assert api.requests == [EXPERIMENT] * 2


@pytest.mark.parametrize(
    "term, pager",
    (("xterm-color", "cat"), ("dumb", "less")),
    ids=["notebook cell", "dumb terminal"],
)
def test_wait_not_redrawn(steps, monkeypatch, term, pager):
    """One line per state where a drawing does not replace the last one, then
    the nodes once"""
    steps(WAITING_EXPERIMENT, WAITING_EXPERIMENT, LAUNCHING, LAUNCHED, RUNNING)
    monkeypatch.setenv("TERM", term)
    monkeypatch.setenv("GIT_PAGER", pager)
    drawings = wait_drawings()
    assert len(drawings) == 1
    assert drawings[0] == [
        "Experiment 421337  Waiting, expected to start at HOUR",
        "Experiment 421337  Launching",
        "Experiment 421337  Running, ends at HOUR",
        "",
        *lines(views.launched_nodes(RUNNING, DEPLOYMENT)),
    ]


def test_wait_in_the_background(steps, monkeypatch):
    """Started with &: nothing is drawn over what is typed, but the last state"""

    class Stdout(TtyStringIO):
        """A terminal given to another command"""

        def fileno(self):
            return 1

    steps(WAITING_EXPERIMENT, LAUNCHING, RUNNING)
    monkeypatch.setattr(os, "tcgetpgrp", lambda _: os.getpgrp() + 1)
    shown = wait_output(stdout=Stdout())
    assert shown.count("Experiment 421337") == 1
    # after an empty line with rich 13.0
    assert shown.lstrip().startswith("Experiment 421337  Running, ends at ")


def test_wait_moved_to_the_background(steps, api, monkeypatch):
    """Ctrl-Z then bg: the end is printed below what was typed since, the lines
    above are not erased"""

    def in_foreground():
        return api.answers[EXPERIMENT] is LAUNCHED

    steps(LAUNCHED, RUNNING)
    monkeypatch.setattr(watch, "in_foreground", in_foreground)
    shown = experiment_output(WAIT)
    last = shown.rindex("Experiment 421337")
    assert "Running" in shown[last:]
    assert "\x1b[1A" not in shown[shown.rindex("Launching") : last]


def test_wait_stopped(steps, capsys):
    """The last state stays above the error"""
    steps(WAITING_EXPERIMENT, ended("Stopped"))
    assert wait_states(code=1)[-1] == "Experiment 421337  Stopped"
    assert "already in state 'Stopped'" in capsys.readouterr().err


def test_wait_timeout(steps, api, capsys, monkeypatch):
    """Why the experiment is cancelled: it was expected to start later"""
    steps(WAITING_EXPERIMENT, WAITING_EXPERIMENT)
    timeout = iter((False, True))
    monkeypatch.setattr("iotlabcli.experiment._timeout", lambda *_: next(timeout))
    api.answers["delete experiments/421337"] = {"id": 421337, "status": "Ok"}
    shown = wait_drawings(f"{WAIT} --timeout 30 --cancel-on-timeout", code=1)
    assert shown[-1] == ["Experiment 421337  Waiting, expected to start at HOUR"]
    assert "Timeout reached, cancelling experiment 421337" in capsys.readouterr().err
    assert api.requests == [EXPERIMENT, "delete experiments/421337"]


@pytest.mark.parametrize("term", ("xterm", "dumb"))
def test_wait_left(steps, capsys, monkeypatch, term):
    """Ctrl-C is an error for the next command, the experiment goes on: the
    word Stopped would be read as its state"""
    steps(LAUNCHING, KeyboardInterrupt)
    monkeypatch.setenv("TERM", term)
    expected = ["Experiment 421337  Launching", "Experiment 421337 goes on"]
    assert wait_drawings(code=1)[-1] == expected
    assert not capsys.readouterr().err


def screen(output, width, height):
    """Text of a terminal after an output. After a line as wide as the terminal,
    the next character goes to the next line. The cursor does not go above the
    top of the terminal"""
    shown = [""]
    row = 0
    for part in re.findall(r"\x1b\[[0-9;?]*[A-Za-z]|.|\n", output):
        wrapped = part.isprintable() and len(shown[row]) == width
        row += {"\n": 1, "\x1b[1A": -1}.get(part, int(wrapped))
        shown += [""] * (row == len(shown))
        row = max(row, len(shown) - height, 0)
        if part == "\x1b[2K":
            shown[row] = ""
        elif part.isprintable():
            shown[row] += part
    return "\n".join(shown).rstrip()


@pytest.mark.parametrize("height", (40, 10), ids=["whole", "cut"])
@pytest.mark.parametrize("command", (WATCH, f"{WAIT} --state Terminated"))
def test_screen_after_ctrl_c(steps, monkeypatch, command, height):
    """Only the last state stays. The terminal writes ^C where the cursor is: at
    the end of a table as wide as it, the cursor would go to the next line"""
    stdout = TtyStringIO()

    def ctrl_c(_):
        stdout.write("^C")
        raise KeyboardInterrupt

    steps(RUNNING)
    monkeypatch.setenv("COLUMNS", "60")
    monkeypatch.setenv("LINES", str(height))
    monkeypatch.setattr(watch.time, "sleep", ctrl_c)
    with contextlib.suppress(SystemExit):  # the status of wait
        experiment_output(command, stdout)
    shown = screen(stdout.getvalue(), 60, height)
    assert re.match("Experiment 421337.*  Running", shown)
    assert shown.endswith("\nExperiment 421337 goes on")
    assert "^C" not in shown


def test_wait_unknown_answer(steps):
    """The state is enough"""
    steps({"state": "Waiting"}, {**RUNNING, "start_date": "yesterday"})
    assert wait_drawings() == [
        ["* Experiment 421337"],
        ["* Experiment 421337  Waiting"],
        ["* Experiment 421337  Running"],
        ["Experiment 421337  Running"],
    ]


def test_wait_cursor(steps):
    """The cursor is not hidden, as with --watch"""
    steps(RUNNING)
    shown = experiment_output(WAIT)
    before = shown[: shown.index("Running")]
    assert before.rindex("\x1b[?25h") > before.rindex("\x1b[?25l")


def test_wait_without_utf8(steps):
    """A terminal that has only ASCII characters"""

    class Stdout(TtyStringIO):
        """A terminal in the C locale"""

        encoding = "ascii"

    steps(WAITING_EXPERIMENT, RUNNING)
    assert wait_output(stdout=Stdout()).isascii()
    steps(WAITING_EXPERIMENT, RUNNING)
    assert not wait_output().isascii()


@pytest.mark.parametrize(
    "seconds, expected", ((0, "0 s"), (59.9, "59 s"), (125, "2 min 5 s"))
)
def test_wait_time_spent(monkeypatch, seconds, expected):
    """The time spent to wait"""
    now = [1000.0]
    monkeypatch.setattr(watch.time, "monotonic", lambda: now[0])
    exp = watch.WaitedExperiment(None, 421337)
    now[0] += seconds
    assert lines(exp)[0][2:] == f"Experiment 421337  {expected}"


def test_in_foreground(monkeypatch):
    """The commands that can't tell are not in the background"""
    monkeypatch.setattr("sys.stdout", StringIO())
    assert watch.in_foreground()  # no file descriptor
    terminal = type("Stdout", (), {"fileno": lambda _: 1})()
    monkeypatch.setattr("sys.stdout", terminal)
    monkeypatch.setattr(os, "tcgetpgrp", lambda _: os.getpgrp())
    assert watch.in_foreground()
    monkeypatch.setattr(os, "tcgetpgrp", lambda _: os.getpgrp() + 1)
    assert not watch.in_foreground()
    monkeypatch.delattr(os, "tcgetpgrp")
    assert watch.in_foreground()  # Windows
