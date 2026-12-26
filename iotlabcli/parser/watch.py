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

"""Display of an experiment until its end, and its deployment"""

import os
import time
from datetime import datetime
from typing import Any, NamedTuple
from urllib.error import HTTPError

from rich.console import Group, RenderableType
from rich.live import Live
from rich.text import Text

from iotlabcli import experiment
from iotlabcli.experiment import STOPPED_STATES
from iotlabcli.parser import common, views

# seconds between two requests, as iotlab-experiment wait
STEP = 5
# seconds before a request without answer is given up
TIMEOUT = 30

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


class Answer(NamedTuple):
    """An answer of the API about the experiment"""

    state: str
    view: RenderableType
    hour: str


class WatchedExperiment:
    """An experiment asked again until its end"""

    def __init__(self, api: Any, exp_id: int) -> None:
        self.api = api
        self.api.timeout = TIMEOUT
        self.exp_id = exp_id
        self.nodes: dict[str, list[str]] | None = None
        self.answering = True
        self.last = self._ask()

    def _ask(self) -> Answer:
        """Ask the experiment, and its deployment until it is known"""
        try:
            exp = experiment.get_experiment(self.api, self.exp_id)
            self.nodes = self.nodes or deployment(self.api, exp)
            view = views.experiment_details(exp, self.nodes)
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


def watch_experiment(api: Any, exp_id: int) -> None:
    """Display an experiment until its end. Ctrl-C leaves the display, the
    experiment goes on"""
    exp = WatchedExperiment(api, exp_id)
    with Live(console=common.console(), auto_refresh=False) as live:
        # hidden by rich: a display suspended (Ctrl-Z) or killed would leave a
        # terminal without cursor
        live.console.show_cursor(True)
        try:
            while not exp.ended():
                live.update(exp.display(), refresh=True)
                time.sleep(STEP)
                exp.ask_again()
        except KeyboardInterrupt:
            pass
        live.update(exp.last.view)  # drawn at the end of the display
    if not exp.ended():
        common.show(exp.left())
