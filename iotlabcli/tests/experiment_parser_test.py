# -*- coding: utf-8 -*-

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

"""Test the iotlabcli.experiment_parser module"""
# pylint: disable=too-many-public-methods
# pylint: disable=invalid-name

import argparse
import json
import os
import tempfile
import unittest
import warnings
from io import StringIO
from unittest.mock import patch

import iotlabcli.parser.experiment as experiment_parser
from iotlabcli import experiment
from iotlabcli.tests import resource_file
from iotlabcli.tests.my_mock import MainMock


class TestMainInfoParser(MainMock):
    """Test experiment.parser."""

    def setUp(self):
        MainMock.setUp(self)
        experiment.AliasNodes._alias = 0  # pylint:disable=protected-access

    @patch("iotlabcli.experiment.info_experiment")
    def test_main_info_parser(self, info_exp):
        """Run experiment_parser.main.info"""
        info_exp.return_value = {}

        experiment_parser.main(["info", "--list"])
        info_exp.assert_called_with(self.api, False)
        experiment_parser.main(["info", "--list-id", "--site", "grenoble"])
        info_exp.assert_called_with(self.api, True, site="grenoble")

        # test deprecated info parser print usage
        self.assertRaises(SystemExit, experiment_parser.main, ["info", "-h"])

        # Use other selections
        experiment_parser.main(["info", "--list", "--archi", "m3", "--state", "Alive"])
        info_exp.assert_called_with(self.api, False, archi="m3", state="Alive")

        experiment_parser.main(
            ["info", "--list-id", "--site", "lille", "--archi", "m3"]
        )
        info_exp.assert_called_with(self.api, True, site="lille", archi="m3")

    @patch("iotlabcli.experiment.stop_experiment")
    def test_main_stop_parser(self, stop_exp):
        """Run experiment_parser.main.stop"""
        stop_exp.return_value = {}
        experiment_parser.main(["stop"])
        stop_exp.assert_called_with(self.api, 123)
        experiment_parser.main(["stop", "-i", "345"])
        stop_exp.assert_called_with(self.api, 345)

    @patch("iotlabcli.experiment.get_experiments_list")
    @patch("iotlabcli.experiment.get_experiment")
    def test_main_get_parser(self, get_exp, get_exp_list):
        """Run experiment_parser.main.get"""
        get_exp.return_value = {}
        get_exp_list.return_value = {}

        get_exp.return_value = {"start_date": "2018-01-19T14:54:15Z"}
        experiment_parser.main(["get", "--start-time"])
        get_exp.assert_called_with(self.api, 234, "")

        get_exp.return_value = {"state": "Running"}
        experiment_parser.main(["get", "--exp-state"])
        get_exp.assert_called_with(self.api, 234, "")

        # No value is treated inside
        get_exp.return_value = {}

        experiment_parser.main(["get", "--id", "18", "--print"])
        get_exp.assert_called_with(self.api, 18, "")

        experiment_parser.main(["get", "--nodes"])
        get_exp.assert_called_with(self.api, 123, "nodes")

        experiment_parser.main(["get", "--nodes-id"])
        get_exp.assert_called_with(self.api, 123, "nodes_ids")

        # add deprecated option
        experiment_parser.main(["get", "--resources"])
        get_exp.assert_called_with(self.api, 123, "nodes")

        experiment_parser.main(["get", "--resources-id"])
        get_exp.assert_called_with(self.api, 123, "nodes_ids")

        experiment_parser.main(["get", "--archive"])
        get_exp.assert_called_with(self.api, 123, "data")

        experiment_parser.main(
            ["get", "--list", "--state=Running", "--limit=10", "--offset=50"]
        )
        get_exp_list.assert_called_with(self.api, "Running", 10, 50)

        experiment_parser.main(["get", "--list"])
        get_exp_list.assert_called_with(self.api, None, 0, 0)

    @patch("iotlabcli.experiment.get_experiment")
    def test_deprecation_warnings(self, get_exp):
        """The warnings of get name the caller of the entry point, not a line
        of this package"""
        get_exp.return_value = {
            "state": "Running",
            "start_date": "1970-01-01T00:00:00Z",
        }

        def entry_point(option):
            experiment_parser.main(["get", option])

        def caller(option):
            entry_point(option)

        for option in ("-r", "-ri", "-s", "-st"):
            with warnings.catch_warnings(record=True) as warned:
                caller(option)
            code = caller.__code__
            self.assertEqual(
                [(warning.filename, warning.lineno) for warning in warned],
                [(code.co_filename, code.co_firstlineno + 1)],
                option,
            )

    def test_parser_error(self):
        """Test some parser errors directly"""
        parser = experiment_parser.parse_options()
        # Python3 didn't raised error without subcommand
        self.assertRaises(SystemExit, parser.parse_args, [])

    @patch("iotlabcli.experiment.get_experiment")
    def test_experiment_get_start_time(self, get_exp):
        """Test the get-start-time parser"""
        cmd = ["-u", "test", "-p", "password", "get", "--start-time"]
        args = experiment_parser.parse_options().parse_args(cmd)

        get_exp.return_value = {"start_date": "2018-01-19T14:54:15Z"}
        ret = experiment_parser.get_experiment_parser(args)
        get_exp.assert_called_with(self.api, 234, "")
        # don't expect anything on local time
        self.assertTrue("2018" in ret["local_date"])

        # No start_time
        get_exp.return_value = {"start_date": "1970-01-01T00:00:00Z"}
        ret = experiment_parser.get_experiment_parser(args)
        get_exp.assert_called_with(self.api, 234, "")
        self.assertEqual("Unknown", ret["local_date"])

    @patch("iotlabcli.experiment.get_active_experiments")
    def test_get_experiments(self, get_active_experiments):
        """Run experiment_parser.main.get 'experiments'"""
        get_active_experiments.return_value = {
            "Running": [11667],
            "Waiting": [11668],
        }

        experiment_parser.main(["get", "-e"])
        self.assertEqual(1, get_active_experiments.call_count)
        get_active_experiments.assert_called_with(self.api, running_only=True)
        get_active_experiments.reset_mock()

        experiment_parser.main(["get", "--experiments", "--active"])
        self.assertEqual(1, get_active_experiments.call_count)
        get_active_experiments.assert_called_with(self.api, running_only=False)
        get_active_experiments.reset_mock()

    @patch("iotlabcli.experiment.submit_experiment")
    def test_main_submit_parser(self, submit_exp):
        """Run experiment_parser.main.submit"""
        submit_exp.return_value = {}

        # Physical tests
        experiment_parser.main(
            [
                "submit",
                "--name",
                "exp_name",
                "--duration",
                "20",
                "--reservation",
                "314159",
                "--list",
                "grenoble,m3,1-5",
            ]
        )
        resources = [
            experiment.exp_resources(
                [f"m3-{i}.grenoble.iot-lab.info" for i in range(1, 6)], None, None
            )
        ]
        submit_exp.assert_called_with(
            self.api, "exp_name", 20, resources, 314159, False, None
        )

        # print with simple options
        nodes = [experiment.exp_resources(["m3-1.grenoble.iot-lab.info"])]
        experiment_parser.main(["submit", "-p", "-d", "20", "-l", "grenoble,m3,1"])
        submit_exp.assert_called_with(self.api, None, 20, nodes, None, True, None)

        # Alias tests
        experiment_parser.main(
            [
                "submit",
                "-d",
                "20",
                "-l",
                "1,archi=m3:at86rf231+site=grenoble,firmware.elf,profile1",
                "-l",
                "2,archi=m3:at86rf231+site=grenoble,firmware.elf,profile1",
                "-l",
                "3,archi=m3:at86rf231+site=grenoble,firmware_2.elf,profile2",
            ]
        )
        experiment.AliasNodes._alias = 0  # pylint:disable=protected-access
        resources = [
            experiment.exp_resources(
                experiment.AliasNodes(1, "grenoble", "m3:at86rf231", False),
                "firmware.elf",
                "profile1",
            ),
            experiment.exp_resources(
                experiment.AliasNodes(2, "grenoble", "m3:at86rf231", False),
                "firmware.elf",
                "profile1",
            ),
            experiment.exp_resources(
                experiment.AliasNodes(3, "grenoble", "m3:at86rf231", False),
                "firmware_2.elf",
                "profile2",
            ),
        ]

        submit_exp.assert_called_with(self.api, None, 20, resources, None, False, None)

    @patch("iotlabcli.experiment.submit_experiment")
    def test_main_submit_parser_assocs(self, submit_exp):
        """Run experiment_parser.main.submit mobility."""
        submit_exp.return_value = {}

        # Physical tests
        experiment_parser.main(
            [
                "submit",
                "--name",
                "exp_name",
                "--duration",
                "20",
                "--list",
                ("grenoble,m3,1,mobility=controlled,kernel=linux,firmware=m3.elf"),
            ]
        )

        assocs = {"mobility": "controlled", "kernel": "linux"}
        resources = [
            experiment.exp_resources(
                ["m3-1.grenoble.iot-lab.info"], "m3.elf", None, **assocs
            )
        ]
        submit_exp.assert_called_with(
            self.api, "exp_name", 20, resources, None, False, None
        )

    @patch("iotlabcli.experiment.submit_experiment")
    def test_main_submit_parser_site_assocs(self, submit_exp):
        """Run experiment_parser.main.submit site associations."""
        script_sh = resource_file("script.sh")
        script_2_sh = resource_file("script_2.sh")
        scriptconfig = resource_file("scriptconfig")

        submit_exp.return_value = {}

        # Groupped assocs
        experiment_parser.main(
            [
                "submit",
                "--name",
                "exp_name",
                "--duration",
                "20",
                "--list",
                "grenoble,m3,1",
                "--list",
                "strasbourg,m3,1",
                "--site-association",
                f"grenoble,strasbourg,script={script_sh}",
            ]
        )

        sites_assocs = [
            experiment.site_association(
                "grenoble.iot-lab.info", "strasbourg.iot-lab.info", script=script_sh
            ),
        ]

        resources = [
            experiment.exp_resources(["m3-1.grenoble.iot-lab.info"]),
            experiment.exp_resources(["m3-1.strasbourg.iot-lab.info"]),
        ]
        submit_exp.assert_called_with(
            self.api, "exp_name", 20, resources, None, False, sites_assocs
        )

        # Different assocs
        experiment_parser.main(
            [
                "submit",
                "--name",
                "exp_name",
                "--duration",
                "20",
                "--list",
                "grenoble,m3,1",
                "--list",
                "strasbourg,m3,1",
                "--site-association",
                f"grenoble,script={script_sh},ipv6=2001::",
                "--site-association",
                f"strasbourg,script={script_2_sh},scriptconfig={scriptconfig}",
            ]
        )

        sites_assocs = [
            experiment.site_association(
                "grenoble.iot-lab.info", script=script_sh, ipv6="2001::"
            ),
            experiment.site_association(
                "strasbourg.iot-lab.info", script=script_2_sh, scriptconfig=scriptconfig
            ),
        ]

        resources = [
            experiment.exp_resources(["m3-1.grenoble.iot-lab.info"]),
            experiment.exp_resources(["m3-1.strasbourg.iot-lab.info"]),
        ]
        submit_exp.assert_called_with(
            self.api, "exp_name", 20, resources, None, False, sites_assocs
        )

    def test_main_submit_parser_error(self):
        """Run experiment_parser.main.submit with error"""
        # Physical tests
        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            [
                "submit",
                "--duration",
                "20",
                "-l",
                "grenoble,m3,1-5,firmware, profile,toomanyvalues",
            ],
        )

        # Physical tests
        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            ["submit", "--duration", "20", "-l", "grenoble,m3,100-1"],
        )

    def test_main_submit_parser_site_assocs_error(self):
        """Run experiment_parser.main.submit with site assocs error"""
        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            [
                "submit",
                "--duration",
                "20",
                "-l",
                "grenoble,m3,1",
                "--site-association",
                "invalid,script=test",
            ],
        )
        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            [
                "submit",
                "--duration",
                "20",
                "-l",
                "grenoble,m3,1",
                "--site-association",
                "grenoble",
            ],
        )

    def test_main_submit_helps(self):
        """Run experiment_parser.main helps messages."""
        with patch("sys.stdout", StringIO()) as stdout:
            self.assertRaises(
                SystemExit, experiment_parser.main, ["submit", "--help-list"]
            )
            output = stdout.getvalue()
            self.assertTrue(output.startswith("Resources list\n"))
        with patch("sys.stdout", StringIO()) as stdout:
            self.assertRaises(
                SystemExit,
                experiment_parser.main,
                ["submit", "--help-site-association"],
            )
            output = stdout.getvalue()
            self.assertTrue(output.startswith("Site associations\n"))

    @patch("iotlabcli.experiment.wait_experiment")
    def test_main_wait_parser(self, wait_exp):
        """Run experiment_parser.main.info"""
        wait_exp.return_value = {}

        experiment_parser.main(["wait"])
        wait_exp.assert_called_with(
            self.api, 234, "Running", 5, experiment.WAIT_TIMEOUT_DEFAULT, False
        )
        experiment_parser.main(
            [
                "wait",
                "--id",
                "42",
                "--state",
                "Launching,Running",
                "--step",
                "1",
                "--timeout",
                "60",
            ]
        )
        wait_exp.assert_called_with(self.api, 42, "Launching,Running", 1, 60, False)
        experiment_parser.main(
            [
                "wait",
                "--id",
                "42",
                "--state",
                "Launching,Running",
                "--step",
                "1",
                "--timeout",
                "60",
                "--cancel-on-timeout",
            ]
        )
        wait_exp.assert_called_with(self.api, 42, "Launching,Running", 1, 60, True)

    @patch("iotlabcli.experiment.load_experiment")
    def test_main_load_parser(self, load_exp):
        """Run experiment_parser.main.load"""
        load_exp.return_value = {}

        experiment_parser.main(
            [
                "load",
                "-f",
                "../test_exp.json",
                "-l",
                "~/firmware.elf",
                "-l",
                "./firmware_2.elf",
            ]
        )
        load_exp.assert_called_with(
            self.api, "../test_exp.json", ["~/firmware.elf", "./firmware_2.elf"]
        )

        # Deprecated, not documented anymore but keep it working
        experiment_parser.main(
            ["load", "-f", "../test_exp.json", "-l", "~/firmware.elf,./firmware_2.elf"]
        )
        load_exp.assert_called_with(
            self.api, "../test_exp.json", ["~/firmware.elf", "./firmware_2.elf"]
        )

    @patch("iotlabcli.recipe.check")
    def test_main_check_parser(self, check):
        """Run experiment_parser.main.check: no credentials, no server"""
        check.return_value = {"valid": True}
        with patch("iotlabcli.auth.get_user_credentials") as credentials:
            experiment_parser.main(
                ["check", "-f", "recipes/exp.yml", "-l", "a.elf", "-l", "b/c.sh"]
            )
            credentials.assert_not_called()
        check.assert_called_with("recipes/exp.yml", ["a.elf", "b/c.sh"])
        self.assertRaises(SystemExit, experiment_parser.main, ["check"])

    def test_main_check_parser_error(self):
        """check error: usage, the errors of the recipe, exit status 2"""
        path = resource_file("test_exp.json")
        with patch("iotlabcli.recipe.validate", return_value=["duration: bad"]):
            with patch("sys.stderr", new_callable=StringIO) as stderr:
                with self.assertRaises(SystemExit) as exit_err:
                    experiment_parser.main(["check", "-f", path])
        self.assertEqual(2, exit_err.exception.code)
        self.assertIn(
            f"{path}: invalid experiment description:\n  duration: bad",
            stderr.getvalue(),
        )

    @patch("iotlabcli.experiment.submit_experiment")
    def test_main_submit_print_options(self, submit_exp):
        """--print-json alias of -p, --print-yaml"""
        submit_exp.return_value = {"duration": 20, "type": "physical", "nodes": []}
        nodes = [experiment.exp_resources(["m3-1.grenoble.iot-lab.info"])]
        experiment_parser.main(
            ["submit", "--print-json", "-d", "20", "-l", "grenoble,m3,1"]
        )
        submit_exp.assert_called_with(self.api, None, 20, nodes, None, True, None)

        with patch("sys.stdout", new_callable=StringIO) as stdout:
            experiment_parser.main(
                ["submit", "--print-yaml", "-d", "20", "-l", "grenoble,m3,1"]
            )
        submit_exp.assert_called_with(self.api, None, 20, nodes, None, True, None)
        self.assertEqual("duration: 20\nnodes: []\n", stdout.getvalue())

        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            ["submit", "-p", "--print-yaml", "-d", "20", "-l", "grenoble,m3,1"],
        )

    @patch("iotlabcli.experiment.reload_experiment")
    def test_main_reload_parser(self, reload_exp):
        """Run experiment_parser.main.info"""
        reload_exp.return_value = {}

        experiment_parser.main(["reload", "-i", "123"])
        reload_exp.assert_called_with(self.api, 123, None, None)
        experiment_parser.main(
            ["reload", "--id", "123", "--duration", "120", "--reservation", "314159"]
        )
        reload_exp.assert_called_with(self.api, 123, 120, 314159)

        # Exp id is required
        self.assertRaises(SystemExit, experiment_parser.main, ["reload"])

    @patch("iotlabcli.experiment.script_experiment")
    def test_main_script_parser(self, script):
        """Run experiment_parser.main.run"""
        # Run script
        script_sh = resource_file("script.sh")
        scriptconfig = resource_file("scriptconfig")

        script.return_value = {}
        experiment_parser.main(["script", "--run", f"grenoble,script={script_sh}"])
        script.assert_called_with(
            self.api,
            123,
            "run",
            experiment.site_association("grenoble.iot-lab.info", script=script_sh),
        )

        # Multiple sites
        experiment_parser.main(
            ["script", "--run", f"grenoble,strasbourg,script={script_sh}"]
        )
        script.assert_called_with(
            self.api,
            123,
            "run",
            experiment.site_association(
                "grenoble.iot-lab.info", "strasbourg.iot-lab.info", script=script_sh
            ),
        )

        # Multiple sites associations
        script.return_value = {}
        experiment_parser.main(
            [
                "script",
                "--run",
                f"grenoble,script={script_sh},scriptconfig={scriptconfig}",
                f"strasbourg,script={script_sh}",
            ]
        )
        script.assert_called_with(
            self.api,
            123,
            "run",
            experiment.site_association(
                "grenoble.iot-lab.info", script=script_sh, scriptconfig=scriptconfig
            ),
            experiment.site_association("strasbourg.iot-lab.info", script=script_sh),
        )

        # Error no arguments
        self.assertRaises(SystemExit, experiment_parser.main, ["script", "--run"])
        # Unknown assoc
        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            ["script", "--run", f"grenoble,script={script_sh},assoc=new"],
        )
        # Error no script
        self.assertRaises(
            SystemExit,
            experiment_parser.main,
            ["script", "--run", "grenoble,assoc=test"],
        )
        self.assertRaises(
            SystemExit, experiment_parser.main, ["script", "--run", "assoc=test"]
        )

        # kill script
        experiment_parser.main(["script", "--kill"])
        script.assert_called_with(self.api, 123, "kill")

        experiment_parser.main(["script", "--kill", "grenoble"])
        script.assert_called_with(self.api, 123, "kill", "grenoble.iot-lab.info")

        experiment_parser.main(["script", "--kill", "grenoble", "strasbourg"])
        script.assert_called_with(
            self.api, 123, "kill", "grenoble.iot-lab.info", "strasbourg.iot-lab.info"
        )

        # Status script
        experiment_parser.main(["script", "--status"])
        script.assert_called_with(self.api, 123, "status")

        experiment_parser.main(["script", "--status", "grenoble"])
        script.assert_called_with(self.api, 123, "status", "grenoble.iot-lab.info")

        experiment_parser.main(["script", "--status", "grenoble", "strasbourg"])
        script.assert_called_with(
            self.api, 123, "status", "grenoble.iot-lab.info", "strasbourg.iot-lab.info"
        )


# pylint:disable=protected-access
class TestAssociationParser(unittest.TestCase):
    """Test _extract_associations associations."""

    def _assert_assoc(self, params, expected):
        """Check given params return expected associations."""
        ret = experiment_parser._extract_associations(params)
        self.assertEqual(ret, expected)

    def _assert_fail_assoc(self, params):
        """Check given params fails."""
        self.assertRaises(ValueError, experiment_parser._extract_associations, params)

    def test_legacy_assocs(self):
        """Valid legacy mode associations."""

        # Nothing given
        self._assert_assoc([], {})
        self._assert_assoc(["", ""], {})

        # Only one
        self._assert_assoc(["tutorial_m3.elf"], {"firmware": "tutorial_m3.elf"})
        self._assert_assoc(["", "battery"], {"profile": "battery"})
        # Firmware and profile
        self._assert_assoc(
            ["tuto_m3.elf", "battery"],
            {"firmware": "tuto_m3.elf", "profile": "battery"},
        )

    def test_valid_new_assocs(self):
        """Valid new mode associations."""
        # Nothing given
        self._assert_assoc(["", "", "firmware="], {})

        # With new value
        self._assert_assoc(
            ["tuto_m3.elf", "battery", "mobility=JHall"],
            {"firmware": "tuto_m3.elf", "profile": "battery", "mobility": "JHall"},
        )
        self._assert_assoc(
            ["", "battery", "mobility=JHall"],
            {"profile": "battery", "mobility": "JHall"},
        )
        self._assert_assoc(["", "firmware=m3.elf"], {"firmware": "m3.elf"})

    def test_bare_image_warning(self):
        """A bare OCI reference warns on stderr, oci: does not."""
        with patch("sys.stderr", new_callable=StringIO) as err:
            experiment_parser._check_image("jdoe/img:1")
        self.assertIn("deprecated", err.getvalue())
        with patch("sys.stderr", new_callable=StringIO) as err:
            experiment_parser._check_image("oci:jdoe/img:1")
        self.assertEqual("", err.getvalue())

    def test_default_image_no_warning(self):
        """'default' is kept as is, without warning."""
        with patch("sys.stderr", new_callable=StringIO) as err:
            self.assertEqual("default", experiment_parser._check_image("default"))
        self.assertEqual("", err.getvalue())

    def test_invalid_image_message(self):
        """The message names the accepted values, the value is cut."""
        with self.assertRaises(ValueError) as ctx:
            experiment_parser._check_image("A" * 300)
        message = str(ctx.exception)
        self.assertIn("expected yocto:<distro>, oci or oci:<reference>", message)
        self.assertLess(len(message), 200)

    def test_image_assoc(self):
        """Image association: OCI image reference."""
        self._assert_assoc(
            ["", "image=docker.io/jdoe/orin-ros:1.0"],
            {"image": "oci:docker.io/jdoe/orin-ros:1.0"},
        )
        self._assert_assoc(
            ["fw.elf", "image=jdoe/img@sha256:" + "a" * 64],
            {"firmware": "fw.elf", "image": "oci:jdoe/img@sha256:" + "a" * 64},
        )
        self._assert_assoc(["", "image=yocto:dunfell"], {"image": "yocto:dunfell"})
        self._assert_assoc(["", "image=oci"], {"image": "oci"})
        self._assert_assoc(["", "image=default"], {"image": "default"})
        self._assert_assoc(
            ["", "image=oci:docker.io/jdoe/x:1"],
            {"image": "oci:docker.io/jdoe/x:1"},
        )
        self._assert_fail_assoc(["image=yocto:"])
        self._assert_fail_assoc(["image=yocto:Dunfell"])
        self._assert_fail_assoc(["image=oci:jdoe/Image"])
        self._assert_fail_assoc(["image=jdoe/Image"])
        self._assert_fail_assoc(["image=--help"])
        self._assert_fail_assoc(["image=jdoe/img:1;reboot"])

    @patch("iotlabcli.parser.common.sites_list", return_value=["saclay"])
    def test_image_resources(self, _sites_list):
        """Image association in the experiment resources."""
        resources = experiment_parser.exp_resources_from_str(
            "saclay,custom,8,image=docker.io/jdoe/orin-ros:1.0"
        )
        self.assertEqual(
            resources["associations"], {"image": "oci:docker.io/jdoe/orin-ros:1.0"}
        )
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.exp_resources_from_str,
            "saclay,custom,8,image=Bad",
        )

    def test_invalid_legacy_assocs(self):
        """Invalid legacy mode associations."""
        self._assert_fail_assoc(["tuto.elf", "battery", "extra_unknown"])

    def test_invalid_new_assocs(self):
        """Invalid new mode associations."""
        self._assert_fail_assoc(["mobility=JHall", "m3.elf"])
        self._assert_fail_assoc(["m3.elf", "mobility=JHall", "batt"])
        self._assert_fail_assoc(["m3.elf", "firmware=tuto.elf"])
        self._assert_fail_assoc(["val aue"])


class TestSiteAssociationParser(unittest.TestCase):
    """Test site_association_from_str parser."""

    def _test_site_assocs_from_str(self, assoc_str, *sites, **kwassocs):
        """Test if sites association is the expected one."""
        self.assertEqual(
            experiment_parser.site_association_from_str(assoc_str),
            experiment.site_association(*sites, **kwassocs),
        )

    def test_site_assoctiations_from_str(self):
        """Test site_association_from_str."""
        # Multi site
        self._test_site_assocs_from_str(
            "grenoble,strasbourg,script=iotlabcli/tests/script.sh",
            *("grenoble.iot-lab.info", "strasbourg.iot-lab.info"),
            **{"script": "iotlabcli/tests/script.sh"},
        )

        # Multi associations
        self._test_site_assocs_from_str(
            "grenoble,script=iotlabcli/tests/script.sh,ipv6=2001::",
            *("grenoble.iot-lab.info",),
            **{"script": "iotlabcli/tests/script.sh", "ipv6": "2001::"},
        )

    def test_site_assoctiation_from_str_invalid(self):
        """Test invalid site_association_from_str."""
        # Invalid association
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.site_association_from_str,
            "grenoble",
        )

        # Invalid site
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.site_association_from_str,
            "invalid,script=test",
        )

        # No site
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.site_association_from_str,
            "script=test",
        )

        # Invalid args/kwargs with site after
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.site_association_from_str,
            "script=test,grenoble",
        )


class TestRunSiteAssociationParser(unittest.TestCase):
    """Test run_site_association_from_str parser."""

    def _test_run_site_assocs_from_str(self, assoc_str, *sites, **kwassocs):
        """Test if sites association is the expected one."""
        self.assertEqual(
            experiment_parser.run_site_association_from_str(assoc_str),
            experiment.site_association(*sites, **kwassocs),
        )

    def test_run_site_assoctiations_from_str(self):
        """Test run_site_association_from_str."""
        # Multi site
        self._test_run_site_assocs_from_str(
            "grenoble,strasbourg,script=iotlabcli/tests/script.sh",
            *("grenoble.iot-lab.info", "strasbourg.iot-lab.info"),
            **{"script": "iotlabcli/tests/script.sh"},
        )

        # script and siteconfig in any order
        self._test_run_site_assocs_from_str(
            (
                "grenoble"
                ",scriptconfig=iotlabcli/tests/scriptconfig"
                ",script=iotlabcli/tests/script.sh"
            ),
            *("grenoble.iot-lab.info",),
            **{
                "script": "iotlabcli/tests/script.sh",
                "scriptconfig": "iotlabcli/tests/scriptconfig",
            },
        )

    def test_run_site_assoctiation_from_str_invalid(self):
        """Test invalid run_site_association_from_str."""
        # Invalid association
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.run_site_association_from_str,
            ("grenoble,script=iotlabcli/tests/script.sh,ipv6=aaaa::1/64"),
        )

        # No 'association'
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.run_site_association_from_str,
            "grenoble",
        )

        # 'scriptconfig' and no 'script'
        self.assertRaises(
            argparse.ArgumentTypeError,
            experiment_parser.run_site_association_from_str,
            "grenoble,scriptconfig=iotlabcli/tests/scriptconfig",
        )


class TestPrintYamlRoundTrip(MainMock):
    """submit --print-yaml > recipe.yml, then load -f recipe.yml"""

    def setUp(self):
        MainMock.setUp(self)
        experiment.AliasNodes._alias = 0  # pylint:disable=protected-access
        self._tmp = tempfile.TemporaryDirectory()  # pylint:disable=consider-using-with
        self._cwd = os.getcwd()
        os.chdir(self._tmp.name)
        for path in ("build/fw.elf", "scripts/run.sh", "scripts/conf"):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as _fd:
                _fd.write(path)

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()
        MainMock.tearDown(self)

    def _stdout(self, args):
        with patch("sys.stdout", new_callable=StringIO) as stdout:
            experiment_parser.main(args)
        return stdout.getvalue()

    def test_print_yaml_paths_round_trip(self):
        """Paths given to submit are kept, the recipe replays from here"""
        submit = [
            "submit",
            "-d",
            "20",
            "-l",
            "grenoble,m3,1-2,./build/../build/fw.elf",
            "-s",
            "grenoble,script=scripts/run.sh,scriptconfig=scripts/conf",
        ]
        text = self._stdout(submit + ["--print-yaml"])
        self.assertIn("file: build/fw.elf", text)
        self.assertIn("file: scripts/run.sh", text)
        self.assertIn("config: scripts/conf", text)
        print_json = json.loads(self._stdout(submit + ["--print-json"]))

        with open("recipe.yml", "w") as _fd:
            _fd.write(text)
        self._stdout(["load", "-f", "recipe.yml"])
        files = self.api.submit_experiment.call_args[0][0]
        self.assertEqual(print_json, json.loads(files[experiment.EXP_FILENAME]))
        self.assertEqual(b"build/fw.elf", files["fw.elf"])
