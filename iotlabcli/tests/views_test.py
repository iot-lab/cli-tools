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

"""Test the iotlabcli.parser.views module"""

import re
import time
from datetime import date
from io import StringIO

import pytest
from rich.console import Console

from iotlabcli.parser import views

# the lines drawn by rich (box drawing characters), in ASCII for the tests
ASCII = str.maketrans({0x2500: "-", 0x2501: "=", 0x2578: "=", 0x257A: "="})


@pytest.fixture(autouse=True)
def december_in_paris(monkeypatch):
    """The dates of the API are UTC, shown in the local time"""
    monkeypatch.setenv("TZ", "Europe/Paris")
    time.tzset()
    monkeypatch.setattr(views, "today", lambda: date(2026, 12, 26))
    yield
    monkeypatch.undo()
    time.tzset()


def lines(view, width=80):
    """Lines of a view on a terminal of 80 columns, without colors"""
    out = StringIO()
    Console(file=out, width=width, color_system=None, markup=False).print(view)
    return [line.rstrip() for line in out.getvalue().translate(ASCII).splitlines()]


def rows(view, width=80):
    """Cells of the lines of a view, without the empty and drawn lines"""
    return [
        re.split(r" {2,}", line.strip())
        for line in lines(view, width)
        if line.strip(" -")
    ]


def nodes_of(site, archi, *ids):
    """Network addresses of nodes"""
    return [f"{archi}-{num}.{site}.iot-lab.info" for num in ids]


def many_nodes(count):
    """Answer of the API with this number of nodes, not in their order"""
    return {
        "items": [
            {"network_address": node, "archi": "m3:at86rf231", "state": "Alive"}
            for node in nodes_of("lille", "m3", *range(count, 0, -1))
        ]
    }


NOT_SET = "1970-01-01T00:00:00Z"
RPL_ROOT = nodes_of("grenoble", "m3", 1)
RPL_NODES = nodes_of("grenoble", "m3", 2, 3, 4, 5, 6, 7, 8, 9, 10)
LINUX = nodes_of("saclay", "a8", 101, 103)

RUNNING = {
    "effective_duration": 12,
    "firmwareassociations": [
        {"firmwarename": "rpl-root.elf", "nodes": RPL_ROOT},
        {"firmwarename": "rpl-node.elf", "nodes": RPL_NODES},
    ],
    "id": 421337,
    "name": "rpl-convergence",
    "nb_nodes": 12,
    "nodes": LINUX + RPL_NODES + RPL_ROOT,
    "profileassociations": [{"profilename": "consumption", "nodes": RPL_ROOT}],
    "scheduled_date": "1970-01-01T00:00:00Z",
    "start_date": "2026-12-26T13:02:10Z",
    "state": "Running",
    "stop_date": "1970-01-01T00:00:00Z",
    "submission_date": "2026-12-26T13:01:00Z",
    "submitted_duration": 30,
    "type": "physical",
    "user": "jdoe",
}
DEPLOYMENT = {
    "0": RPL_ROOT + [node for node in RPL_NODES if "m3-7." not in node] + LINUX,
    "1": nodes_of("grenoble", "m3", 7),
}
WAITING = {
    "effective_duration": 0,
    "id": 421340,
    "name": "ble-scan",
    "nb_nodes": 0,
    "nodes": [
        {
            "alias": "1",
            "nbnodes": 5,
            "properties": {
                "archi": "m3:at86rf231",
                "mobile": False,
                "site": "grenoble",
            },
        },
        {
            "alias": "2",
            "nbnodes": 1,
            "properties": {
                "archi": "m3:at86rf231",
                "mobile": True,
                "site": "grenoble",
            },
        },
    ],
    "firmwareassociations": [{"firmwarename": "scan.elf", "nodes": ["1"]}],
    "scheduled_date": "2026-12-26T13:40:00Z",
    "start_date": "1970-01-01T00:00:00Z",
    "state": "Waiting",
    "stop_date": "1970-01-01T00:00:00Z",
    "submission_date": "2026-12-26T13:01:00Z",
    "submitted_duration": 20,
    "type": "alias",
    "user": "jdoe",
}


def ended(state="Terminated", **values):
    """An experiment ended the day before"""
    return {
        **RUNNING,
        "state": state,
        "effective_duration": 30,
        "submission_date": "2026-12-25T15:34:39Z",
        "start_date": "2026-12-25T15:34:41Z",
        "stop_date": "2026-12-25T16:04:52Z",
        **values,
    }


def test_experiment_running():
    """The state, the time, the nodes, one line per group of the same nodes"""
    assert lines(views.experiment_details(RUNNING, DEPLOYMENT)) == [
        "Experiment 421337  rpl-convergence  Running",
        "",
        # without colors, only the time spent is drawn in the bar
        "Time     ============                    12 of 30 min, ends at 14:32",
        "Started  14:02 (submitted at 14:01)",
        "Nodes    12: 11 success, 1 failed",
        "",
        "Site       Archi   Nodes      Deployment   Firmware       Profile",
        "---------------------------------------------------------------------",
        "grenoble   m3      1          success      rpl-root.elf   consumption",
        "grenoble   m3      2-6+8-10   success      rpl-node.elf",
        "grenoble   m3      7          failed       rpl-node.elf",
        "saclay     a8      101+103    success",
    ]


def test_experiment_deployed():
    """The deployment is a success on all the nodes"""
    deployment = {"0": RUNNING["nodes"]}
    assert ["Nodes", "12 success"] in rows(
        views.experiment_details(RUNNING, deployment)
    )


def test_experiment_finishing():
    """Stopped before its end, or past it: no end announced"""
    shown = rows(views.experiment_details({**RUNNING, "state": "Finishing"}))
    assert shown[1] == ["Time", "============", "12 of 30 min"]


def test_experiment_without_deployment():
    """The deployment is not known: no column for it"""
    shown = rows(views.experiment_details(RUNNING))
    assert ["Nodes", "12"] in shown
    assert ["Site", "Archi", "Nodes", "Firmware", "Profile"] in shown
    assert ["grenoble", "m3", "2-10", "rpl-node.elf"] in shown


def test_experiment_waiting():
    """The nodes are not chosen yet, the start is the one expected by OAR"""
    assert rows(views.experiment_details(WAITING)) == [
        ["Experiment 421340", "ble-scan", "Waiting"],
        ["Time", "20 min, expected to start at 14:40"],
        ["Submitted", "14:01"],
        ["Nodes", "6"],
        ["Site", "Archi", "Nodes", "Firmware"],
        ["grenoble", "m3:at86rf231", "5 nodes", "scan.elf"],
        ["grenoble", "m3:at86rf231", "1 mobile node"],
    ]


def test_experiment_waiting_without_expected_start():
    """OAR has no expected start yet"""
    waiting = {**WAITING, "scheduled_date": "1970-01-01T00:00:00Z"}
    assert ["Time", "20 min"] in rows(views.experiment_details(waiting))
    del waiting["scheduled_date"]
    assert ["Time", "20 min"] in rows(views.experiment_details(waiting))


def test_launched_nodes():
    """The nodes chosen by OAR, with their deployment once it is known"""
    launching = {**RUNNING, "state": "Launching", "start_date": NOT_SET}
    assert rows(views.launched_nodes(launching)) == [
        ["Site", "Archi", "Nodes", "Firmware", "Profile"],
        ["grenoble", "m3", "1", "rpl-root.elf", "consumption"],
        ["grenoble", "m3", "2-10", "rpl-node.elf"],
        ["saclay", "a8", "101+103"],
    ]
    titles = ["Site", "Archi", "Nodes", "Deployment", "Firmware", "Profile"]
    for exp in (RUNNING, ended()):
        assert rows(views.launched_nodes(exp, DEPLOYMENT))[0] == titles


@pytest.mark.parametrize(
    "exp",
    (
        WAITING,
        {**WAITING, "state": "Launching"},
        {**RUNNING, "state": "Waiting", "start_date": NOT_SET},
        ended("Stopped", start_date=NOT_SET),
    ),
    ids=["waiting", "launched just now", "waiting for its nodes", "never started"],
)
def test_no_launched_nodes(exp):
    """OAR has not chosen the nodes, or the experiment does not have them yet"""
    assert views.launched_nodes(exp) is None


@pytest.mark.parametrize(
    "exp, expected",
    (
        (WAITING, "Experiment 421340  Waiting, expected to start at 14:40"),
        (
            {**WAITING, "scheduled_date": "2026-12-28T08:00:00Z"},
            "Experiment 421340  Waiting, expected to start at 2026-12-28 09:00",
        ),
        ({**WAITING, "scheduled_date": None}, "Experiment 421340  Waiting"),
        ({**WAITING, "state": "Launching"}, "Experiment 421340  Launching"),
        (RUNNING, "Experiment 421337  Running, ends at 14:32"),
        ({**RUNNING, "state": "Finishing"}, "Experiment 421337  Finishing"),
        (ended("Stopped"), "Experiment 421337  Stopped"),
    ),
    ids=[
        "waiting",
        "reservation",
        "start not known",
        "launching",
        "running",
        "finishing",
        "stopped",
    ],
)
def test_experiment_state(exp, expected):
    """One line: the state, and what comes next when it is known"""
    assert lines(views.experiment_state(exp)) == [expected]


@pytest.mark.parametrize(
    "exp, expected",
    (
        (ended(), "30 min, ended at 2026-12-25 17:04"),
        (
            ended("Stopped", effective_duration=4, stop_date="2026-12-25T15:38:50Z"),
            "4 of 30 min, ended at 2026-12-25 16:38",
        ),
        (
            ended("Stopped", effective_duration=0, start_date="1970-01-01T00:00:00Z"),
            "30 min, never started",
        ),
        (ended("Stopped", effective_duration=4, stop_date=None), "4 of 30 min"),
        (
            # OAR keeps the date asked as the start and the end of the job
            ended(
                "Stopped",
                effective_duration=0,
                start_date="2026-12-28T09:00:00Z",
                stop_date="2026-12-28T09:00:00Z",
            ),
            "30 min, never started",
        ),
    ),
    ids=[
        "terminated",
        "stopped",
        "never started",
        "end not known",
        "reservation cancelled",
    ],
)
def test_experiment_ended(exp, expected):
    """How long an ended experiment ran"""
    assert ["Time", expected] in rows(views.experiment_details(exp))


def test_experiment_without_firmware():
    """Only the columns with something to show; the short experiments of the
    Java API have null associations and no name"""
    exp = {
        **RUNNING,
        "firmwareassociations": None,
        "profileassociations": None,
        "associations": None,
        "siteassociations": None,
        "name": None,
        "nodes": LINUX,
    }
    shown = rows(views.experiment_details(exp))
    assert shown[0] == ["Experiment 421337", "Running"]
    assert shown[-2:] == [["Site", "Archi", "Nodes"], ["saclay", "a8", "101+103"]]


def test_experiment_other_associations():
    """The images of the Linux nodes, the scripts of the frontends"""
    exp = {
        **RUNNING,
        "firmwareassociations": None,
        "profileassociations": None,
        "associations": {"image": [{"imagename": "yocto:walnascar", "nodes": LINUX}]},
        "siteassociations": {
            "script": [
                {
                    "scriptname": "run.sh",
                    "sites": ["grenoble.iot-lab.info", "saclay.iot-lab.info"],
                }
            ],
            "scriptconfig": [
                {"scriptconfigname": "run.cfg", "sites": ["saclay.iot-lab.info"]}
            ],
        },
        "nodes": LINUX,
    }
    shown = rows(views.experiment_details(exp))
    assert ["Script", "run.sh on grenoble, saclay"] in shown
    assert ["Scriptconfig", "run.cfg on saclay"] in shown
    assert shown[-2:] == [
        ["Site", "Archi", "Nodes", "Image"],
        ["saclay", "a8", "101+103", "yocto:walnascar"],
    ]


@pytest.mark.parametrize(
    "first, root, node",
    (("fw.elf", "fw.elf", "fw.elf (21cfd1ec)"), ("root.elf", "root.elf", "fw.elf")),
    ids=["same name", "other name"],
)
def test_experiment_hashed_firmware(first, root, node):
    """The hash of a firmware, before its name, only tells apart two firmwares
    of the same name"""
    hashed = "21cfd1ec3bb7c883ba1d9d9fde58cb9a_fw.elf"
    exp = {
        **RUNNING,
        "firmwareassociations": [
            {"firmwarename": first, "nodes": RPL_ROOT},
            {"firmwarename": hashed, "nodes": RPL_NODES},
        ],
        "profileassociations": None,
        "nodes": RPL_ROOT + RPL_NODES,
    }
    assert rows(views.experiment_details(exp))[-2:] == [
        ["grenoble", "m3", "1", root],
        ["grenoble", "m3", "2-10", node],
    ]


def test_many_nodes():
    """The numbers of the nodes are never cut"""
    ids = range(1, 200, 2)
    exp = {
        **RUNNING,
        "firmwareassociations": None,
        "profileassociations": None,
        "nodes": nodes_of("grenoble", "m3", *ids),
    }
    shown = lines(views.experiment_details(exp))
    first = next(
        index for index, line in enumerate(shown) if line.startswith("grenoble")
    )
    cells = [line.split()[-1] for line in shown[first:]]
    assert "".join(cells) == "+".join(str(num) for num in ids)
    assert all(cell.endswith("+") for cell in cells[:-1])
    assert max(len(line) for line in shown) <= 80


@pytest.mark.parametrize("width", (30, 45, 60, 75))
@pytest.mark.parametrize(
    "view",
    (
        views.experiment_details(RUNNING, DEPLOYMENT),
        views.experiments_list({"items": [RUNNING, ended(), WAITING]}),
        views.nodes_list(
            {
                "items": [
                    {
                        "network_address": "arduino-zero-12.strasbourg.iot-lab.info",
                        "archi": "arduino-zero:xbee",
                        "state": "Suspected",
                        "x": "20.10",
                        "y": "26.76",
                        "z": "-0.04",
                    }
                ]
            }
        ),
    ),
    ids=["experiment", "experiments", "nodes"],
)
def test_narrow_terminal(view, width):
    """The texts are folded, never cut"""

    def characters(columns):
        drawn = str.maketrans("", "", " =-")
        text = "".join(lines(view, columns)).translate(drawn)
        return sorted(text)

    assert max(len(line) for line in lines(view, width)) <= width
    assert characters(width) == characters(200)


def test_control_characters():
    """A name never drives the terminal"""
    exp = {**RUNNING, "name": "a\x1b[2Jb\nc[red]"}
    assert lines(views.experiment_details(exp))[0] == (
        "Experiment 421337  a [2Jb c[red]  Running"
    )


EXPERIMENTS_LIST = """\
    Id   Name              State        Nodes   Start                 Duration
------------------------------------------------------------------------------
421288   consumption       Terminated      12   2026-12-25 16:34        30 min
421290   consumption       Stopped         12   2026-12-25 16:34    4 / 30 min
421337   rpl-convergence   Running         12   today 14:02        12 / 30 min
421340   ble-scan          Waiting          6   expected 14:40          20 min
"""


def test_experiments():
    """The list of the experiments, one per line"""
    answer = {
        "items": [
            ended(id=421288, name="consumption"),
            ended("Stopped", id=421290, name="consumption", effective_duration=4),
            RUNNING,
            {**WAITING, "nb_nodes": 6},
        ]
    }
    assert lines(views.experiments_list(answer)) == EXPERIMENTS_LIST.splitlines()


@pytest.mark.parametrize(
    "count, chosen, shown, note",
    (
        (50, False, 50, []),
        (
            120,
            False,
            50,
            [
                "The last 50 of 120 experiments. --limit 0 shows them all, --offset and"
                " --limit a part of them."
            ],
        ),
        (120, True, 120, []),
    ),
    ids=["short", "long", "chosen"],
)
def test_long_list_of_experiments(count, chosen, shown, note):
    """The last experiments of a long list, all the ones that are chosen"""
    answer = {"items": [ended(id=100 + num) for num in range(count)]}
    output = lines(views.experiments_list(answer, chosen), width=200)
    ids = [int(line.split()[0]) for line in output[2 : 2 + shown]]
    assert ids == list(range(100 + count - shown, 100 + count))
    assert output[2 + shown :] == ([""] + note if note else [])


def test_experiment_never_started():
    """No start for an experiment stopped before it"""
    exp = ended("Stopped", effective_duration=0, start_date="1970-01-01T00:00:00Z")
    assert rows(views.experiments_list({"items": [exp]}))[1] == [
        "421337",
        "rpl-convergence",
        "Stopped",
        "12",
        "0 / 30 min",
    ]


def test_experiments_of_the_testbed():
    """The running experiments of iotlab-status, with their user"""
    answer = {"items": [{**RUNNING, "name": None}]}
    assert rows(views.testbed_experiments(answer)) == [
        ["Id", "Name", "User", "State", "Nodes", "Start", "Duration"],
        ["421337", "jdoe", "Running", "12", "today 14:02", "12 / 30 min"],
    ]


@pytest.mark.parametrize(
    "limit, shown, note",
    (
        (None, 50, "The last 50 of 60 experiments. --limit 0 shows them all."),
        (0, 60, ""),
        (3, 3, "The last 3 of 60 experiments. --limit 0 shows them all."),
    ),
    ids=["default", "all", "limit"],
)
def test_many_experiments_of_the_testbed(limit, shown, note):
    """The last experiments that run"""
    answer = {"items": [{**RUNNING, "id": 100 + num} for num in range(60)]}
    output = lines(views.testbed_experiments(answer, limit), width=100)
    ids = [int(line.split()[0]) for line in output[2 : 2 + shown]]
    assert ids == list(range(160 - shown, 160))
    assert output[2 + shown :] == (["", note] if note else [])


@pytest.mark.parametrize(
    "view",
    (views.experiments_list, views.testbed_experiments, views.active_experiments),
)
def test_no_experiment(view):
    """A sentence instead of an empty table"""
    answer = {} if view is views.active_experiments else {"items": []}
    assert lines(view(answer)) == ["No experiment"]


def test_active_experiments():
    """The ids of the experiments per state"""
    answer = {"Waiting": [421340, 421341], "Running": [421337]}
    assert rows(views.active_experiments(answer)) == [
        ["Running", "421337"],
        ["Waiting", "421340 421341"],
    ]


def test_one_line_results():
    """Results of the commands on an experiment"""
    assert lines(views.experiment_submitted({"id": 123})) == [
        "Experiment 123 submitted"
    ]
    assert lines(views.experiment_stopped({"id": 123, "status": "Delete request"})) == [
        "Experiment 123: Delete request"
    ]
    assert lines(views.experiment_archive(123, "Written")) == [
        "Experiment 123 written to 123.tar.gz"
    ]


def test_experiment_nodes():
    """The nodes in the order of their numbers"""
    node = {
        "archi": "m3:at86rf231",
        "network_address": "m3-10.grenoble.iot-lab.info",
        "site": "grenoble",
        "state": "Alive",
        "uid": "b564",
        "x": "20.10",
        "y": "26.76",
        "z": "-0.04",
    }
    linux = {
        "archi": "a8:at86rf231",
        "network_address": "a8-1.saclay.iot-lab.info",
        "state": "Suspected",
        "x": " ",
        "y": None,
    }
    second = {**node, "network_address": "m3-2.grenoble.iot-lab.info"}
    assert rows(views.nodes_list({"items": [linux, node, second]})) == [
        ["Node", "Archi", "State", "Position"],
        ["m3-2.grenoble.iot-lab.info", "m3:at86rf231", "Alive", "20.10 26.76 -0.04"],
        ["m3-10.grenoble.iot-lab.info", "m3:at86rf231", "Alive", "20.10 26.76 -0.04"],
        ["a8-1.saclay.iot-lab.info", "a8:at86rf231", "Suspected"],
    ]
    assert lines(views.nodes_list({"items": []})) == ["No node"]


def test_node_without_position():
    """The position is unknown, in the words of the API"""
    node = {**many_nodes(1)["items"][0], "x": "--", "y": "--", "z": "--"}
    assert rows(views.nodes_list({"items": [node]}))[1] == [
        "m3-1.lille.iot-lab.info",
        "m3:at86rf231",
        "Alive",
    ]


FIRST_NODES = (
    "The first 50 of 120 nodes. --limit 0 shows them all, -ni only their numbers."
)


@pytest.mark.parametrize(
    "options, shown, note",
    (
        ({}, 50, FIRST_NODES),
        (
            {"filters": "--site, --archi and --state"},
            50,
            FIRST_NODES + " --site, --archi and --state choose them.",
        ),
        ({"limit": 0}, 120, ""),
        ({"limit": 500}, 120, ""),
        ({"limit": 10}, 10, FIRST_NODES.replace("50", "10")),
    ),
    ids=["default", "filters", "all", "more than all", "limit"],
)
def test_long_list_of_nodes(options, shown, note):
    """The first nodes of a long list, and how to see the other ones"""
    output = lines(views.nodes_list(many_nodes(120), **options), width=200)
    names = [line.split()[0] for line in output[2 : 2 + shown]]
    assert names == nodes_of("lille", "m3", *range(1, shown + 1))
    assert output[2 + shown :] == (["", note] if note else [])


def test_experiment_nodes_ids():
    """The nodes of an experiment in the format of the -l option"""
    answer = {
        "items": [
            {"saclay": {"a8": "101+103"}},
            {"grenoble": {"m3": "1-10", "a8": "3"}},
        ]
    }
    assert rows(views.experiment_nodes_ids(answer)) == [
        ["Site", "Archi", "Nodes"],
        ["grenoble", "a8", "3"],
        ["grenoble", "m3", "1-10"],
        ["saclay", "a8", "101+103"],
    ]
    assert lines(views.experiment_nodes_ids({"items": []})) == ["No node"]


def test_nodes_results():
    """The nodes per result, ready to be given to -l"""
    assert lines(views.nodes_results(DEPLOYMENT)) == [
        "11 done   grenoble,m3,1-6+8-10",
        "          saclay,a8,101+103",
        "1 failed  grenoble,m3,7",
    ]
    assert rows(views.deployment_results({"0": RPL_ROOT, "1": []})) == [
        ["1 success", "grenoble,m3,1"]
    ]
    assert rows(views.nodes_results({"2": ["grenoble.iot-lab.info"]})) == [
        ["1 failed (2)", "grenoble.iot-lab.info"]
    ]
    assert lines(views.nodes_results({"0": []})) == ["No node"]


def test_scripts_results():
    """The result of a command on the scripts, their status for --status"""
    status = {
        "0": {"saclay.iot-lab.info": "Idle\n", "grenoble.iot-lab.info": "Running\n"},
        "1": {"lille.iot-lab.info": ""},
    }
    assert rows(views.scripts_results(status)) == [
        ["grenoble", "Running"],
        ["saclay", "Idle"],
        ["lille", "failed"],
    ]
    assert rows(views.scripts_results({"0": {"lille.iot-lab.info": ""}})) == [
        ["lille", "done"]
    ]
    assert rows(views.scripts_results({"1": {"lille.iot-lab.info": "no script"}})) == [
        ["lille", "failed: no script"]
    ]
    assert lines(views.scripts_results({})) == ["No site"]


def test_checked_recipe():
    """The recipe is valid, its files are found"""
    answer = {
        "file": "recipes/rpl.yml",
        "valid": True,
        "files": {
            "build/node.elf": "recipes/build/node.elf",
            "build/root.elf": "recipes/build/root.elf",
        },
    }
    assert lines(views.description_checked(answer)) == [
        "recipes/rpl.yml is valid",
        "Files  recipes/build/node.elf",
        "       recipes/build/root.elf",
    ]
    path = "/home/jdoe/" + "a-long-directory/" * 5 + "node.elf"
    shown = lines(views.description_checked({**answer, "files": {"node.elf": path}}))
    assert "".join(line[7:] for line in shown[1:]) == path
    assert lines(views.description_checked({**answer, "files": {}})) == [
        "recipes/rpl.yml is valid"
    ]


def test_sites():
    """The nodes per site and archi, the mobile ones when there are"""
    grenoble = {
        "site": "grenoble",
        "archis": [
            {"archi": "m3:at86rf231", "total": 380, "mobile": 2},
            {"archi": "a8:at86rf231", "total": 210, "mobile": 0},
        ],
    }
    lille = {
        "site": "lille",
        "archis": [{"archi": "m3:at86rf231", "total": 9, "mobile": 0}],
    }
    assert rows(views.sites_list({"items": [lille, grenoble]})) == [
        ["Site", "Archi", "Count", "Mobile"],
        ["grenoble", "a8:at86rf231", "210", "0"],
        ["grenoble", "m3:at86rf231", "380", "2"],
        ["lille", "m3:at86rf231", "9", "0"],
    ]
    assert rows(views.sites_list({"items": [lille]})) == [
        ["Site", "Archi", "Count"],
        ["lille", "m3:at86rf231", "9"],
    ]


def test_testbed_nodes_ids():
    """The nodes per site, archi and state, in the format of the -l option"""
    answer = {
        "items": [
            {
                "site": "grenoble",
                "archis": [
                    {
                        "archi": "m3:at86rf231",
                        "states": [
                            {"state": "Suspected", "ids": "4+9"},
                            {"state": "Alive", "ids": "1-3+5-8"},
                        ],
                    }
                ],
            }
        ]
    }
    assert rows(views.testbed_nodes_ids(answer)) == [
        ["Site", "Archi", "State", "Count", "Nodes"],
        ["grenoble", "m3:at86rf231", "Alive", "7", "1-3+5-8"],
        ["grenoble", "m3:at86rf231", "Suspected", "2", "4+9"],
    ]
    assert lines(views.testbed_nodes_ids({"items": []})) == ["No node"]


# 100 nodes, 9 lines of numbers on a terminal of 80 columns
ODD_NODES = "+".join(str(num) for num in range(1, 200, 2))


def many_nodes_ids(count):
    """Answer of the API with this number of groups of 100 nodes"""
    states = [{"state": "Alive", "ids": ODD_NODES}]
    archis = [{"archi": f"archi{num:02}", "states": states} for num in range(count)]
    return {"items": [{"site": "grenoble", "archis": archis}]}


NUMBERS_CUT = (
    "Some numbers are not shown. --limit 0 shows them all, --site, --archi and --state"
    " choose the nodes."
)


@pytest.mark.parametrize(
    "count, limit, width, cut",
    (
        (5, None, 80, False),
        (8, None, 80, True),
        (8, None, 600, False),
        (8, 0, 80, False),
        (8, 100, 80, False),
        (1, 5, 80, True),
    ),
    ids=["short", "long", "wide terminal", "all", "higher limit", "lower limit"],
)
def test_long_testbed_nodes_ids(count, limit, width, cut):
    """All the numbers, or one line per group when there would be too many lines"""
    output = lines(views.testbed_nodes_ids(many_nodes_ids(count), limit), width)
    table = "\n".join(output).partition("\n\n")[0].splitlines()[2:]
    numbers = "".join(line.split()[-1] for line in table)
    if not cut:
        assert numbers == ODD_NODES * count
        assert NUMBERS_CUT not in " ".join(output)
        return
    assert len(table) == count
    for num, line in enumerate(table):
        site, archi, state, nodes, ids = line.split()
        assert (site, archi, state) == ("grenoble", f"archi{num:02}", "Alive")
        assert nodes == "100"
        assert ids.startswith("1+3+5+") and ids.endswith("+...")
        assert len(line) <= width
    assert " ".join(output).endswith(NUMBERS_CUT)


def test_site_images():
    """The images as they are given to image="""
    answer = {
        "rpi3": {
            "default": "walnascar",
            "default_image": "yocto:walnascar",
            "distros": ["dunfell", "walnascar"],
        },
        "jetson-orin": {"default": None, "default_image": "oci", "distros": []},
        "a8": {"default": "walnascar", "distros": ["walnascar"]},
    }
    assert rows(views.site_images(answer)) == [
        ["Archi", "Default", "Yocto images"],
        ["a8", "yocto:walnascar", "yocto:walnascar"],
        ["jetson-orin", "oci"],
        ["rpi3", "yocto:walnascar", "yocto:dunfell yocto:walnascar"],
    ]
    assert lines(views.site_images({})) == ["No image"]


RSSI = {
    "nodearch": "m3",
    "power": "dc",
    "profilename": "rssi",
    "radio": {
        "channels": [11, 12],
        "mode": "rssi",
        "num_per_channel": 10,
        "period": 100,
    },
}
SNIFFER = {
    "nodearch": "m3",
    "power": "dc",
    "profilename": "sniffer",
    "radio": {"channels": [26], "mode": "sniffer", "num_per_channel": None},
    "consumption": None,
}
CONSUMPTION = {
    "consumption": {
        "average": 4,
        "current": True,
        "period": 8244,
        "power": True,
        "voltage": False,
    },
    "events": {"gpios": ["gpio1", "gpio2"]},
    "nodearch": "custom",
    "outputs": ["jsonl", "streaming"],
    "power": "dc",
    "profilename": "live",
    "streaming": {"period": 100},
}


PROFILES_LIST = """\
Name      Archi    Consumption      Radio                    GPIO events
-------------------------------------------------------------------------
rssi      m3                        rssi on 11, 12
                                    100 ms, 10 per channel
sniffer   m3                        sniffer on 26
live      custom   current, power                            gpio1, gpio2
                   8244 us, avg 4
"""


def test_profiles():
    """The profiles, the columns with something to show"""
    live = {**CONSUMPTION, "outputs": None}
    assert lines(views.profiles_list([RSSI, SNIFFER, live])) == (
        PROFILES_LIST.splitlines()
    )
    assert lines(views.profiles_list([])) == ["No profile"]


def test_profile_outputs():
    """The files of the measures, then their streaming"""
    outputs = {**CONSUMPTION, "outputs": ["oml", "streaming", "jsonl"]}
    assert rows(views.profile(outputs)) == [
        ["Name", "Archi", "Consumption", "Outputs", "GPIO events"],
        ["live", "custom", "current, power", "oml, jsonl", "gpio1, gpio2"],
        ["8244 us, avg 4", "streaming every 100 ms"],
    ]


@pytest.mark.parametrize(
    "streaming, expected",
    (
        ({}, "streaming"),
        ({"period": 100}, "streaming every 100 ms"),
        (
            {"period": 0, "streams": ["radio"], "destinations": ["iotlab", "lab"]},
            "streaming of radio to iotlab, lab",
        ),
    ),
    ids=["default", "period", "streams and destinations"],
)
def test_profile_streaming(streaming, expected):
    """What is streamed, and where, when it is not the default"""
    outputs = {**RSSI, "outputs": ["streaming"], "streaming": streaming}
    shown = rows(views.profile(outputs), 120)
    assert shown[1] == ["rssi", "m3", "rssi on 11, 12", expected]


def test_profile_power():
    """The power supply, when a profile does not have the default one"""
    battery = {**SNIFFER, "power": "battery"}
    assert rows(views.profiles_list([RSSI, battery]))[0] == [
        "Name",
        "Archi",
        "Power",
        "Radio",
    ]


def test_profile_of_one_channel():
    """No number of measures per channel for one channel"""
    radio = {"channels": [11], "mode": "rssi", "num_per_channel": 0, "period": 1}
    shown = rows(views.profile({**RSSI, "radio": radio}))
    assert shown[1:] == [["rssi", "m3", "rssi on 11"], ["1 ms"]]


def test_profile_without_measure():
    """A consumption without any measure is not shown"""
    measures = {"current": False, "power": False, "voltage": False}
    nothing = {"consumption": {**CONSUMPTION["consumption"], **measures}}
    shown = rows(views.profile({**SNIFFER, **nothing}))
    assert shown == [["Name", "Archi", "Radio"], ["sniffer", "m3", "sniffer on 26"]]


def test_profile_without_average():
    """A consumption with its period only"""
    consumption = {"current": True, "period": 100}
    shown = rows(views.profile({**SNIFFER, "radio": None, "consumption": consumption}))
    assert shown[1:] == [["sniffer", "m3", "current"], ["100 us"]]


def test_profile_saved():
    """Profile added or loaded"""
    assert lines(views.profile_saved(RSSI)) == ["Profile rssi saved"]


def test_destinations():
    """The destinations of the streamed measures, never their secret"""
    answer = [
        {
            "name": "lab",
            "url": "https://influx.example.org/api/v2/write?org=lab&bucket=iot",
            "auth": "token",
            "secret_set": True,
        }
    ]
    assert rows(views.destinations_list(answer), 100) == [
        ["Name", "URL", "Auth", "Secret"],
        ["lab", answer[0]["url"], "token", "yes"],
    ]
    assert lines(views.destinations_list([])) == ["No destination"]


def test_tokens():
    """The personal tokens, with the id that revokes them"""
    laptop = {
        "jti": "4f0c9c0e-1c58-4b1f-9b3c-0a1b2c3d4e5f",
        "name": "laptop",
        "scopes": ["read", "experiments"],
        "created": "2026-12-05T11:00:00.123456+00:00",
        "expires": "2027-12-05T11:00:00+00:00",
        "last_used": "2026-12-26T13:05:00+00:00",
    }
    never = {**laptop, "name": "ci", "expires": None, "last_used": None}
    assert lines(views.tokens_list([laptop, never])) == [
        "laptop",
        "Id         4f0c9c0e-1c58-4b1f-9b3c-0a1b2c3d4e5f",
        "Scopes     read, experiments",
        "Created    2026-12-05 12:00",
        "Expires    2027-12-05 12:00",
        "Last used  14:05",
        "",
        "ci",
        "Id         4f0c9c0e-1c58-4b1f-9b3c-0a1b2c3d4e5f",
        "Scopes     read, experiments",
        "Created    2026-12-05 12:00",
        "Expires    never",
        "Last used  never",
    ]
    assert lines(views.tokens_list([])) == ["No token"]
