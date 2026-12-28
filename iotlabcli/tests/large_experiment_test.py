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

"""Test the list of nodes of the large experiments, in all the displays"""

import re

import pytest
from rich.table import Table

from iotlabcli.parser import views
from iotlabcli.tests.terminal_test import experiment_output
from iotlabcli.tests.views_test import LINUX, RUNNING, WAITING, lines, nodes_of, rows

EXPERIMENT = "get experiments/421337"
ALL_NODES = "iotlab-experiment get -p -i 421337 --limit 0 shows all the nodes."


def large_experiment(firmwares=1):
    """400 nodes that do not follow each other, and the result of their
    deployment
    :param firmwares: number of firmwares, each for the same number of nodes"""
    nodes = nodes_of("lille", "m3", *range(1, 800, 2))
    exp = {
        **RUNNING,
        "nodes": nodes + LINUX,
        "firmwareassociations": [
            {"firmwarename": f"node-{num}.elf", "nodes": nodes[num::firmwares]}
            for num in range(firmwares)
        ],
    }
    failed = nodes_of("lille", "m3", 7, 799)
    success = [node for node in exp["nodes"] if node not in failed]
    return exp, {"0": success, "1": failed}


def test_launched_nodes():
    """One line per group of nodes: its count and its first numbers, the failed
    ones first"""
    shown = lines(views.launched_nodes(*large_experiment()))
    assert [re.split(r" {2,}", line) for line in shown[:1] + shown[2:]] == [
        ["Site", "Archi", "Count", "Nodes", "Deployment", "Firmware", "Profile"],
        ["lille", "m3", "2", "7+799", "failed", "node-0.elf"],
        ["lille", "m3", "398", "1+3+5+9+11+13+...", "success", "node-0.elf"],
        ["saclay", "a8", "2", "101+103", "success"],
        [""],
        [ALL_NODES],
    ]


def test_many_firmwares():
    """Without the firmwares, when they make too many groups of nodes"""
    shown = rows(views.launched_nodes(*large_experiment(100)))
    numbers = shown[2][3]
    assert numbers.startswith("1+3+5+9+") and numbers.endswith("+...")
    assert shown[:4] == [
        ["Site", "Archi", "Count", "Nodes", "Deployment"],
        ["lille", "m3", "2", "7+799", "failed"],
        ["lille", "m3", "398", numbers, "success"],
        ["saclay", "a8", "2", "101+103", "success"],
    ]


def test_narrow_terminal():
    """Without the firmwares and the profiles, when they do not fit on the line
    of their nodes"""
    view = views.launched_nodes(*large_experiment())
    shown = lines(view, 62)
    assert shown[0].split() == ["Site", "Archi", "Count", "Nodes", "Deployment"]
    assert shown[5] == ""
    assert shown[6:] == [
        "iotlab-experiment get -p -i 421337 --limit 0 shows all the",
        "nodes.",
    ]
    # and again on a wide one
    assert "Firmware" in lines(view, 80)[0]
    # folded, but shown
    assert "398" in "".join(lines(view, 30))


def test_many_archis():
    """The first groups of nodes only"""
    nodes = [f"archi{num}-1.lille.iot-lab.info" for num in range(10, 40)]
    exp = {**RUNNING, "nodes": nodes, "firmwareassociations": []}
    shown = rows(views.launched_nodes(exp, {"0": nodes[:-1], "1": nodes[-1:]}))
    assert shown[1] == ["lille", "archi39", "1", "1", "failed"]
    assert shown[2] == ["lille", "archi10", "1", "1", "success"]
    assert len(shown) == 1 + 10 + 2
    assert shown[-2:] == [["10 of 30 groups of nodes."], [ALL_NODES]]


def test_unknown_names():
    """The name of a resource that is not a node counts for one"""
    exp = {**RUNNING, "nodes": [f"resource{num}" for num in range(20)]}
    assert ["1", "resource0"] in rows(views.launched_nodes(exp))


@pytest.mark.parametrize(
    "limit, whole", ((None, False), (0, True), (1000, True), (50, False))
)
def test_limit(limit, whole):
    """The nodes of get -p are shortened after 50 lines, or --limit"""
    shown = "\n".join(
        lines(views.experiment_details(*large_experiment(), limit=limit), 60)
    )
    assert ("797" in shown) == whole
    assert (ALL_NODES in " ".join(shown.split())) != whole
    assert "402: 400 success, 2 failed" in shown


def test_asked_by_properties():
    """The first nodes asked, one line per alias"""
    alias = WAITING["nodes"][0]
    nodes = [{**alias, "alias": str(num), "nbnodes": num} for num in range(1, 21)]
    exp = {**WAITING, "nodes": nodes, "firmwareassociations": []}
    shown = rows(views.experiment_details(exp, limit=10))
    assert ["grenoble", "m3:at86rf231", "10 nodes"] in shown
    assert ["grenoble", "m3:at86rf231", "11 nodes"] not in shown
    all_nodes = ALL_NODES.replace("421337", "421340")
    assert shown[-2:] == [["10 of 20 groups of nodes."], [all_nodes]]
    assert "20 nodes" in str(rows(views.experiment_details(exp)))


def test_drawn_once(monkeypatch):
    """wait draws the nodes 10 times per second: their table is computed once
    per width of the terminal"""
    computed = []
    render = Table.__rich_console__

    def count(self, console, options):
        computed.append(options.max_width)
        return render(self, console, options)

    monkeypatch.setattr(Table, "__rich_console__", count)
    view = views.launched_nodes(*large_experiment())
    first = lines(view, 80)
    count_first = len(computed)
    assert lines(view, 80) == lines(view, 80) == first
    assert len(computed) == count_first
    assert lines(view, 100) != first
    assert len(computed) > count_first


def test_get_experiment(api):
    """All the nodes with --limit 0"""
    exp, deployment = large_experiment()
    api.answers[EXPERIMENT] = exp
    api.answers[f"{EXPERIMENT}/deployment"] = deployment
    assert "797" not in experiment_output("get -p -i 421337")
    assert "797" in experiment_output("get -p -i 421337 --limit 0")


@pytest.mark.parametrize("options, whole", (("", False), (" --limit 0", True)))
def test_watch(api, monkeypatch, options, whole):
    """The display fits in a terminal of 24 lines, all the nodes with --limit 0"""
    for name, value in (("TERM", "xterm"), ("COLUMNS", "80"), ("LINES", "24")):
        monkeypatch.setenv(name, value)
    exp, deployment = large_experiment()
    api.answers[EXPERIMENT] = {**exp, "state": "Terminated"}
    api.answers[f"{EXPERIMENT}/deployment"] = deployment
    shown = experiment_output(f"get -p --watch -i 421337{options}")
    assert ("--limit 0 shows all the nodes" in shown) != whole
    assert ("797" in shown) == whole
    assert (len(shown.splitlines()) < 24) != whole


def test_wait(api):
    """The same list with wait"""
    exp, deployment = large_experiment()
    api.answers[EXPERIMENT] = exp
    api.answers[f"{EXPERIMENT}/deployment"] = deployment
    shown = experiment_output("wait -i 421337")
    assert "7+799" in shown
    assert "--limit 0 shows all the nodes" in shown
    assert len(shown.splitlines()) < 15
