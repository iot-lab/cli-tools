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

"""Test the output of the commands on a terminal, and elsewhere"""

import json
from io import StringIO
from unittest.mock import patch
from urllib.error import HTTPError

import pytest

from iotlabcli import auth, experiment
from iotlabcli.parser import auth as auth_parser
from iotlabcli.parser import experiment as experiment_parser
from iotlabcli.parser import node as node_parser
from iotlabcli.parser import profile as profile_parser
from iotlabcli.parser import status as status_parser
from iotlabcli.tests.my_mock import TtyStringIO
from iotlabcli.tests.views_test import (
    DEPLOYMENT,
    RSSI,
    RUNNING,
    many_nodes,
    many_nodes_ids,
)


def output(main, command, stdout=None):
    """What a command writes on a terminal, or on `stdout`"""
    stdout = stdout or TtyStringIO()
    with patch("sys.stdout", stdout):
        main(command.split())
    return stdout.getvalue()


def experiment_output(command, stdout=None):
    """What iotlab-experiment writes"""
    return output(experiment_parser.main, command, stdout)


def http_error(code):
    """An error of the API"""
    return HTTPError("url", code, "message", None, None)


def test_get_experiment(api):
    """The experiment and its deployment on a terminal"""
    shown = experiment_output("get -p -i 421337")
    assert "Experiment 421337  rpl-convergence  Running" in shown
    assert "12: 11 success, 1 failed" in shown
    assert api.requests == [
        "get experiments/421337",
        "get experiments/421337/deployment",
    ]


@pytest.mark.parametrize(
    "command, stdout",
    (
        ("get -p -i 421337", StringIO()),
        ("get -p -i 421337 --json", TtyStringIO()),
        ("--json get -p -i 421337", TtyStringIO()),
    ),
    ids=["pipe", "json", "json before the command"],
)
def test_get_experiment_json(api, command, stdout):
    """The answer of the API, with one request, for the scripts"""
    assert json.loads(experiment_output(command, stdout)) == RUNNING
    assert api.requests == ["get experiments/421337"]


def test_get_experiment_query(api):
    """--jmespath and --format, as on a pipe"""
    command = "--jmespath state --format str get -p -i 421337"
    assert experiment_output(command) == "Running\n"
    assert api.requests == ["get experiments/421337"]


@pytest.mark.parametrize("code", (400, 404, 500))
def test_get_experiment_without_deployment(api, code):
    """An API that does not give the deployment"""
    api.answers["get experiments/421337/deployment"] = http_error(code)
    shown = experiment_output("get -p -i 421337")
    assert "Experiment 421337  rpl-convergence  Running" in shown
    assert "success" not in shown


def test_get_experiment_unknown_answer(api):
    """The JSON of an answer that is not the one expected"""
    for answer in ({"name": "a"}, {**RUNNING, "start_date": "yesterday"}, ["a"]):
        api.answers["get experiments/421337"] = answer
        assert json.loads(experiment_output("get -p -i 421337")) == answer


def test_get_experiment_waiting(api):
    """No deployment before the start"""
    shown = experiment_output("get -p -i 421340")
    assert "Experiment 421340  ble-scan  Waiting" in shown
    assert api.requests == ["get experiments/421340"]


@pytest.mark.parametrize(
    "command, request_, answer, expected",
    (
        (
            "get -l",
            "get experiments?state=" + ",".join(experiment.helpers.OAR_STATES),
            {"items": [RUNNING]},
            "421337   rpl-convergence   Running",
        ),
        (
            "get -e",
            "get experiments?state=Running",
            {"items": [RUNNING]},
            "Running  421337",
        ),
        (
            "get -n -i 7",
            "get experiments/7/nodes",
            {
                "items": [
                    {
                        "network_address": "m3-1.grenoble.iot-lab.info",
                        "archi": "m3:at86rf231",
                        "state": "Alive",
                    }
                ]
            },
            "m3-1.grenoble.iot-lab.info   m3:at86rf231   Alive",
        ),
        (
            "get -ni -i 7",
            "get experiments/7/nodes_ids",
            {"items": [{"grenoble": {"m3": "1-3"}}]},
            "grenoble   m3      1-3",
        ),
        ("get -d -i 7", "get experiments/7/deployment", DEPLOYMENT, "11 success"),
        ("stop -i 7", "delete experiments/7", {"id": 7, "status": "Ok"}, "7: Ok"),
        ("reload -i 7", "post experiments/7/reload", {"id": 8}, "8 submitted"),
        (
            "submit -d 1 -l grenoble,m3,1",
            "post experiments",
            {"id": 9},
            "Experiment 9 submitted",
        ),
        (
            "script -i 7 --status",
            "post experiments/7/scripts/status",
            {"0": {"grenoble.iot-lab.info": "Running\n"}},
            "grenoble  Running",
        ),
        (
            "wait -i 421337",
            "get experiments/421337",
            RUNNING,
            "Experiment 421337  Running",
        ),
    ),
    ids=lambda value: value if isinstance(value, str) and " " in value else "",
)
def test_experiment_commands(api, command, request_, answer, expected):
    """The view of each command on a terminal, its JSON in a pipe"""
    for url in (request_, request_ + "&limit=0&offset=0"):
        api.answers[url] = answer
    assert expected in experiment_output(command)
    piped = experiment_output(command, StringIO())
    assert expected not in piped
    json.loads(piped)


@pytest.mark.parametrize(
    "options, shown, query",
    (
        ("", 50, "&limit=0&offset=0"),
        ("--limit 0", 60, "&limit=0&offset=0"),
        ("--offset 0", 60, "&limit=0&offset=0"),
        ("--limit 60", 60, "&limit=60&offset=0"),
        ("--offset 5 --limit 60", 60, "&limit=60&offset=5"),
    ),
)
def test_long_list_of_experiments(api, options, shown, query):
    """The last experiments on a terminal, the ones chosen, all in the JSON"""
    answer = {"items": [{**RUNNING, "id": 1000 + num} for num in range(60)]}
    api.answers["get experiments?state=Running" + query] = answer
    command = f"get -l --state Running {options}"
    table = experiment_output(command)
    assert table.count("rpl-convergence") == shown
    assert "1059   rpl-convergence" in table
    assert ("The last 50 of 60 experiments." in table) == (shown == 50)
    assert json.loads(experiment_output(command, StringIO())) == answer


@pytest.mark.parametrize(
    "main, command, request_, choose",
    (
        (experiment_parser.main, "get -n -i 7", "get experiments/7/nodes", ""),
        (
            status_parser.main,
            "--nodes",
            "get nodes",
            " --site, --archi and --state choose them.",
        ),
    ),
    ids=["experiment", "testbed"],
)
def test_long_list_of_nodes(api, main, command, request_, choose):
    """The first nodes on a terminal, all of them with --limit 0 and in the JSON"""
    answer = many_nodes(60)
    api.answers[request_] = answer
    table = output(main, command)
    assert table.count(".lille.iot-lab.info") == 50
    # the filters are the ones of iotlab-status only
    assert " ".join(table.split()).endswith(
        "The first 50 of 60 nodes. --limit 0 shows them all, -ni only their numbers."
        + choose
    )
    assert output(main, command + " --limit 0").count(".lille.iot-lab.info") == 60
    assert output(main, command + " --limit 5").count(".lille.iot-lab.info") == 5
    assert json.loads(output(main, command, StringIO())) == answer
    assert json.loads(output(main, command + " --limit 5 --json")) == answer


def test_get_archive(api, tmp_path, monkeypatch):
    """The name of the archive"""
    monkeypatch.chdir(tmp_path)
    api.answers["get experiments/7/data"] = b"archive"
    assert experiment_output("get -a -i 7") == "Experiment 7 written to 7.tar.gz\n"
    assert (tmp_path / "7.tar.gz").read_bytes() == b"archive"
    assert experiment_output("get -a -i 7", StringIO()) == '"Written"\n'


def test_load_and_check(api, tmp_path):
    """A recipe checked, then submitted"""
    recipe = tmp_path / "exp.json"
    recipe.write_text(
        '{"duration": 1, "nodes": [{"site": "grenoble", "archi": "m3", "ids": "1"}]}'
    )
    api.answers["post experiments"] = {"id": 10}
    assert experiment_output(f"check -f {recipe}").endswith("exp.json is valid\n")
    assert experiment_output(f"load -f {recipe}") == "Experiment 10 submitted\n"


def test_submission_printed(api):
    """--print-json and --print-yaml print a file, on a terminal too"""
    options = "-d 1 -l grenoble,m3,1"
    printed = json.loads(experiment_output(f"submit --print-json {options}"))
    assert printed["nodes"] == ["m3-1.grenoble.iot-lab.info"]
    assert "duration: 1\n" in experiment_output(f"submit --print-yaml {options}")
    assert not api.requests


@patch("iotlabcli.helpers.deprecate_warn_cmd")
def test_deprecated_get(_, api):
    """The deprecated names of an option have its view, the options without a
    new name keep their JSON"""
    api.answers["get experiments/7/nodes_ids"] = {"items": [{"grenoble": {"m3": "1"}}]}
    assert "grenoble   m3      1" in experiment_output("get -ri -i 7")
    assert experiment_output("get -s -i 421337") == '{\n    "state": "Running"\n}\n'


NODE = {
    "network_address": "m3-1.grenoble.iot-lab.info",
    "archi": "m3:at86rf231",
    "state": "Alive",
}


@pytest.mark.parametrize(
    "command, request_, answer, expected",
    (
        (
            "--sites",
            "get sites/details",
            {
                "items": [
                    {
                        "site": "grenoble",
                        "archis": [{"archi": "m3", "total": 380, "mobile": 0}],
                    }
                ]
            },
            "grenoble   m3        380",
        ),
        (
            "--nodes --site grenoble",
            "get nodes?site=grenoble",
            {"items": [NODE]},
            "m3-1.grenoble.iot-lab.info   m3:at86rf231   Alive",
        ),
        (
            "--nodes-ids",
            "get nodes/ids",
            {
                "items": [
                    {
                        "site": "grenoble",
                        "archis": [
                            {"archi": "m3", "states": [{"state": "Alive", "ids": "1"}]}
                        ],
                    }
                ]
            },
            "grenoble   m3      Alive       1   1",
        ),
        (
            "--experiments-running",
            "get experiments/running",
            {"items": [RUNNING]},
            "421337   rpl-convergence   jdoe   Running",
        ),
        (
            "--images --site saclay",
            "get sites/saclay/yocto",
            {"a8": {"default": "walnascar", "distros": ["walnascar"]}},
            "a8      yocto:walnascar   yocto:walnascar",
        ),
    ),
    ids=["sites", "nodes", "nodes ids", "experiments", "images"],
)
def test_status(api, command, request_, answer, expected):
    """The view of iotlab-status on a terminal, its JSON in a pipe"""
    api.answers[request_] = answer
    assert expected in output(status_parser.main, command)
    assert json.loads(output(status_parser.main, command, StringIO())) == answer
    assert json.loads(output(status_parser.main, f"{command} --json")) == answer


@pytest.mark.parametrize(
    "command, request_, answer, expected",
    (
        ("--nodes-ids", "get nodes/ids", many_nodes_ids(8), ("+...", "+197+199")),
        (
            "--experiments-running",
            "get experiments/running",
            {"items": [{**RUNNING, "id": 100 + num} for num in range(60)]},
            ("The last 50 of 60 experiments.", "109   rpl-convergence"),
        ),
    ),
    ids=["nodes ids", "experiments"],
)
def test_long_status(api, command, request_, answer, expected):
    """A part of a long output on a terminal, all with --limit 0 and in the JSON"""
    shown, hidden = expected
    api.answers[request_] = answer
    table = output(status_parser.main, command)
    assert shown in table and hidden not in table
    table = output(status_parser.main, command + " --limit 0")
    assert shown not in table and hidden in table
    assert json.loads(output(status_parser.main, command, StringIO())) == answer
    assert json.loads(output(status_parser.main, command + " --json")) == answer


def test_node(api):
    """The nodes per result of a command"""
    api.answers["post experiments/7/nodes/reset"] = DEPLOYMENT
    command = "-i 7 --reset"
    shown = output(node_parser.main, command)
    assert "11 done   grenoble,m3,1-6+8-10" in shown
    assert "1 failed  grenoble,m3,7" in shown
    assert json.loads(output(node_parser.main, command, StringIO())) == DEPLOYMENT


@pytest.mark.parametrize(
    "command, request_, answer, expected",
    (
        ("get -l", "get monitoring", [RSSI], "rssi   m3      rssi on 11, 12"),
        ("get -n rssi", "get monitoring/rssi", RSSI, "rssi   m3      rssi on 11, 12"),
        (
            "addm3 -n rssi -rssi -channels 11 -rperiod 1",
            "post monitoring",
            RSSI,
            "Profile rssi saved",
        ),
        (
            "destinations list",
            "get user/streaming/destinations",
            [{"name": "lab", "url": "https://a", "auth": "none", "secret_set": False}],
            "lab    https://a   none   no",
        ),
    ),
    ids=["list", "get", "add", "destinations"],
)
def test_profile(api, command, request_, answer, expected):
    """The view of iotlab-profile on a terminal, its JSON in a pipe"""
    api.answers[request_] = answer
    assert expected in output(profile_parser.main, command)
    assert json.loads(output(profile_parser.main, command, StringIO())) == answer
    assert json.loads(output(profile_parser.main, f"--json {command}")) == answer


def test_json_of_the_destinations(api):
    """--json before and after each sub-command"""
    destinations = [{"name": "lab", "url": "https://a", "auth": "none"}]
    api.answers["get user/streaming/destinations"] = destinations
    for command in (
        "--json destinations list",
        "destinations --json list",
        "destinations list --json",
    ):
        shown = output(profile_parser.main, command)
        assert json.loads(shown) == destinations, command


def test_profile_json(api):
    """addm3 --json prints the profile without adding it, on a terminal too"""
    command = "addm3 -n rssi -rssi -channels 11 -rperiod 1 --json"
    assert json.loads(output(profile_parser.main, command))["profilename"] == "rssi"
    assert not api.requests


def test_auth(api, monkeypatch, tmp_path):
    """Sentences on a terminal, the JSON strings of today in a pipe"""
    monkeypatch.setattr(auth, "RC_FILE", str(tmp_path / "iotlabrc"))
    api.answers = {
        "get user/tokens": [
            {
                "jti": "jti1",
                "name": "laptop",
                "kind": "personal",
                "scopes": ["read"],
                "created": "2026-12-05T11:00:00+00:00",
                "expires": None,
                "last_used": None,
            }
        ],
        "delete user/tokens/jti1": None,
        "post auth/token": http_error(404),
        "get user": {"login": "jdoe"},
    }
    login = "-u jdoe -p password"
    for command, expected, piped in (
        (login, f"Credentials written to {tmp_path / 'iotlabrc'}", "Written"),
        (f"{login} --revoke jti1", "Revoked", "Revoked"),
        ("--logout", "Logged out", "Logged out"),
        ("--logout", "No credentials stored", "No credentials stored"),
    ):
        assert output(auth_parser.main, command) == f"{expected}\n"
        if command != "--logout":
            assert output(auth_parser.main, command, StringIO()) == f'"{piped}"\n'
    assert "Expires    never" in output(auth_parser.main, f"{login} --list-tokens")
