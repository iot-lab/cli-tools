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

"""Displays of an experiment that changes: until its end (get --watch), or
until the state waited for (wait). And its deployment"""

import os
import sys
import time
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any, NamedTuple
from urllib.error import HTTPError

from rich.console import Console, ConsoleOptions, Group, RenderableType
from rich.live import Live
from rich.segment import Segment
from rich.spinner import Spinner
from rich.text import Text

from iotlabcli import experiment
from iotlabcli.experiment import STOPPED_STATES
from iotlabcli.parser import common, views

# seconds between two requests, as iotlab-experiment wait
STEP = 5
# seconds before a request without answer is given up
TIMEOUT = 30
# drawings of iotlab-experiment wait in a second, for its spinner
WAIT_DRAWINGS = 10

# Given by ipykernel to the commands of the notebook cells, the terminal of
# JupyterLab does not have them
NOTEBOOK_CELL = {"TERM": "xterm-color", "GIT_PAGER": "cat"}


def deployment(api: Any, exp: dict[str, Any]) -> dict[str, list[str]] | None:
    """Nodes per result of the deployment of an experiment given by the API.
    None before its start, and when the API does not give them: the rest of
    the experiment is shown"""
    try:
        if views.started(exp):
            return experiment.get_experiment(api, exp["id"], "deployment")
    except (HTTPError, RuntimeError, *common.UNKNOWN_RESULT):
        pass
    return None


class _Drawing:  # pylint: disable=too-few-public-methods
    """A view drawn again later, above an empty line for what the terminal
    writes: after a line as wide as it, the ^C of Ctrl-C would move the cursor to
    the next one, and the first line of the view would not be erased"""

    def __init__(self, view: RenderableType) -> None:
        self.view = view

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> Iterator[Segment]:
        lines = console.render_lines(self.view, options, pad=False)
        room = options.size.height - 1
        if len(lines) > room:  # cut here, rich would cut the empty line
            cut = Segment("...", console.get_style("live.ellipsis"))
            lines = [*lines[: room - 1], [cut]]
        for line in lines:
            yield from line
            yield Segment.line()
        yield Segment.line()


class Answer(NamedTuple):
    """An answer of the API about the experiment"""

    state: str
    view: RenderableType
    hour: str


class WatchedExperiment:
    """An experiment asked again until its end"""

    def __init__(self, api: Any, exp_id: int, limit: int) -> None:
        self.api = api
        self.api.timeout = TIMEOUT
        self.exp_id = exp_id
        self.limit = limit
        self.nodes: dict[str, list[str]] | None = None
        self.answering = True
        self.last = self._ask()

    def _ask(self) -> Answer:
        """Ask the experiment, and its deployment until it is known"""
        try:
            exp = experiment.get_experiment(self.api, self.exp_id)
            self.nodes = self.nodes or deployment(self.api, exp)
            view = views.experiment_details(exp, self.nodes, self.limit)
            return Answer(exp["state"], view, f"{datetime.now():%H:%M:%S}")
        except common.UNKNOWN_RESULT as err:
            raise RuntimeError(f"Unknown answer of the API: {err!r}")

    def ask_again(self) -> None:
        """Ask the experiment; the last answer is kept when the API does not
        answer, or is in error: it is asked at the next step"""
        try:
            self.last = self._ask()
            self.answering = True
        except (HTTPError, RuntimeError) as err:
            if isinstance(err, HTTPError) and err.code < 500:
                raise
            self.answering = False

    def ended(self) -> bool:
        """The experiment is ended"""
        return self.last.state in STOPPED_STATES

    def display(self) -> Group:
        """The last answer. How old it is comes first, the bottom of the
        display is cut on a small terminal"""
        note = Text(f"Updated at {self.last.hour}, Ctrl-C to leave", "dim")
        if not self.answering:
            note = Text(
                f"No answer of the API since {self.last.hour}, asked again every"
                f" {STEP} s, Ctrl-C to leave",
                "red",
            )
        return Group(note, "", self.last.view)

    def left(self) -> str:
        """What is known of the experiment when its display is left"""
        if self.answering:
            return f"Experiment {self.exp_id} goes on"
        return (
            f"Experiment {self.exp_id} was {self.last.state} at {self.last.hour},"
            " no answer of the API since"
        )


def in_notebook() -> bool:
    """In a notebook cell: a terminal, but each drawing is added to the others
    instead of replacing the last one"""
    return all(os.environ.get(name) == value for name, value in NOTEBOOK_CELL.items())


def can_display() -> bool:
    """The terminal can be redrawn"""
    return not common.console().is_dumb_terminal


def watch_experiment(api: Any, exp_id: int, limit: int | None) -> None:
    """Display an experiment until its end. Ctrl-C leaves the display, the
    experiment goes on
    :param limit: lines of the nodes, all of them with 0"""
    limit = views.LIVE_LINES if limit is None else limit
    exp = WatchedExperiment(api, exp_id, limit)
    with Live(console=common.console(), auto_refresh=False) as live:
        # hidden by rich: a display suspended (Ctrl-Z) or killed would leave a
        # terminal without cursor
        live.console.show_cursor(True)
        try:
            while not exp.ended():
                live.update(_Drawing(exp.display()), refresh=True)
                time.sleep(STEP)
                exp.ask_again()
        except KeyboardInterrupt:
            pass
        live.update(exp.last.view)  # drawn at the end of the display
    if not exp.ended():
        common.show(exp.left())


def in_foreground() -> bool:
    """The shell gives the terminal to the command. Not when it is started
    with &, or goes on with bg: a display would be drawn over what is typed"""
    try:
        return os.tcgetpgrp(sys.stdout.fileno()) == os.getpgrp()
    except (AttributeError, OSError):  # Windows, not a terminal with a shell
        return True


class _ForegroundLive(Live):
    """A display drawn in the foreground only. In the background, its end is
    printed once: drawn, it would erase the lines typed since the last drawing"""

    def refresh(self) -> None:
        if in_foreground():
            super().refresh()

    def stop(self) -> None:
        super().stop()
        if not in_foreground():
            self.console.print(self.get_renderable())


class WaitedExperiment:
    """An experiment while its state is waited for: one line, and the nodes
    from their choice by OAR"""

    def __init__(self, api: Any, exp_id: int) -> None:
        self.api = api
        self.exp_id = exp_id
        self.line = Text(f"Experiment {exp_id}")
        self.nodes: RenderableType | None = None
        self.deployment: dict[str, list[str]] | None = None
        self.since = time.monotonic()
        # rich draws the tables in ASCII when it has to, not the spinners
        ascii_only = common.console().options.ascii_only
        self.spinner = Spinner("line" if ascii_only else "dots")

    def update(self, exp: dict[str, Any]) -> bool:
        """Read an answer of the API, True when the line is another one. The
        deployment is asked until it is known"""
        last = self.line
        self.deployment = self.deployment or deployment(self.api, exp)
        try:
            self.line = views.experiment_state(exp)
            self.nodes = views.launched_nodes(exp, self.deployment)
        except common.UNKNOWN_RESULT:  # its dates, its nodes: the state is enough
            known = {"id": self.exp_id, "state": exp["state"]}
            self.line = views.experiment_state(known)
            self.nodes = None
        return self.line != last

    def with_nodes(self, line: RenderableType) -> Group:
        """The line, and the nodes when they are known"""
        return Group(line) if self.nodes is None else Group(line, "", self.nodes)

    def __rich__(self) -> _Drawing:
        """The line between a spinner and the time spent to wait, the nodes"""
        now = time.monotonic()
        minutes, seconds = divmod(int(now - self.since), 60)
        spent = f"{minutes} min {seconds} s" if minutes else f"{seconds} s"
        self.spinner.text = Text.assemble(self.line, "  ", (spent, "dim"))
        return _Drawing(self.with_nodes(self.spinner.render(now)))


def _wait_redrawn(exp: WaitedExperiment, wait: Callable[..., Any]) -> None:
    """The experiment is drawn again, its last state stays on the terminal"""
    with _ForegroundLive(
        exp, console=common.console(), refresh_per_second=WAIT_DRAWINGS
    ) as live:
        live.console.show_cursor(True)  # as in watch_experiment

        def progress(answer: dict[str, Any]) -> None:
            exp.update(answer)
            live.refresh()

        try:
            wait(progress=progress)
        finally:
            live.update(exp.with_nodes(exp.line))


def _wait_line_by_line(exp: WaitedExperiment, wait: Callable[..., Any]) -> None:
    """One line per state then the nodes, where a drawing does not replace the
    last one"""

    def progress(answer: dict[str, Any]) -> None:
        if exp.update(answer):
            common.show(exp.line)

    wait(progress=progress)
    if exp.nodes is not None:
        common.show(Group("", exp.nodes))


def wait_experiment(api: Any, exp_id: int, wait: Callable[..., Any]) -> None:
    """Display the state of an experiment while it is waited for. Ctrl-C ends
    the command, the experiment goes on
    :param wait: experiment.wait_experiment with its arguments but `progress`"""
    exp = WaitedExperiment(api, exp_id)
    redrawn = can_display() and not in_notebook()
    try:
        if redrawn:
            _wait_redrawn(exp, wait)
        else:
            _wait_line_by_line(exp, wait)
    except KeyboardInterrupt:
        common.show(f"Experiment {exp_id} goes on")
        sys.exit(1)
