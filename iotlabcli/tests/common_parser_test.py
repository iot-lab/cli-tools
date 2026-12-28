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

"""Test the iotlabcli.parser.common module"""
# pylint: disable=too-many-public-methods

import argparse
import os
import sys
import unittest
from io import StringIO
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from iotlabcli.parser import common
from iotlabcli.parser.common import print_result
from iotlabcli.tests.my_mock import TtyStringIO, api_mock, api_mock_stop

BUILTIN = "builtins"


class TestCommonParser(unittest.TestCase):
    """Test the iotlab.parser.common module"""

    @patch("iotlabcli.rest.Api.method")
    def test_sites_list(self, _method_get_sites):
        """Run get_sites method"""
        _method_get_sites.return_value = {
            "items": [{"site": "grenoble"}, {"site": "strasbourg"}]
        }

        self.assertEqual(["grenoble", "strasbourg"], common.sites_list())
        self.assertEqual(["grenoble", "strasbourg"], common.sites_list())
        self.assertEqual(1, _method_get_sites.call_count)

    def test_main_cli(self):
        """Run the main-cli function"""
        # Redefinition of function.side_effect type from XXX
        # pylint: disable=redefined-variable-type

        function = Mock(return_value='{"result": 0}')
        parser = Mock()
        parser.error.side_effect = SystemExit

        common.main_cli(function, parser)

        function.side_effect = IOError()
        self.assertRaises(SystemExit, common.main_cli, function, parser)

        with patch("sys.stderr", sys.stdout):
            # HTTPError, both cases
            err = HTTPError(None, 401, "msg", None, None)
            function.side_effect = err
            with patch("sys.stderr", new_callable=StringIO) as stderr:
                self.assertRaises(SystemExit, common.main_cli, function, parser)
            self.assertIn("invalid or expired token", stderr.getvalue())
            self.assertIn("iotlab-auth", stderr.getvalue())
            err = HTTPError(None, 200, "msg", None, None)
            function.side_effect = err
            self.assertRaises(SystemExit, common.main_cli, function, parser)

            # Other exceptions
            function.side_effect = RuntimeError()
            self.assertRaises(SystemExit, common.main_cli, function, parser)

            function.side_effect = KeyboardInterrupt()
            self.assertRaises(SystemExit, common.main_cli, function, parser)

    def test_print_result_sigpipe(self):
        """Test BrokenPipe silent handling

        When executing 'cli_cmd | grep -m1' code may raise a BrokenPipe error
        message. We just want it to be silent"""

        result = {"ret": 0}
        with patch(f"{BUILTIN}.print") as mock_print:
            # Silent BrokenPipe
            mock_print.side_effect = IOError(32, "Broken pipe")
            common.print_result(result)

            # Should raise other errors
            mock_print.side_effect = IOError(28, "No space left on device")
            self.assertRaises(IOError, common.print_result, result)

    def test_print_result(self):
        """verify that print_result can handle None results"""
        self.assertIsNone(print_result(None))

    @staticmethod
    def test_main_cli_jmespath_fmt():
        """Run main_cli with --jmespath and --format options

        Test getting deployed nodes from 'iotlab-experiment get -p'"""
        function = Mock(
            return_value={
                "deploymentresults": {
                    "0": [
                        "a8-5.grenoble.iot-lab.info",
                        "a8-6.grenoble.iot-lab.info",
                        "a8-7.grenoble.iot-lab.info",
                        "a8-8.grenoble.iot-lab.info",
                        "a8-9.grenoble.iot-lab.info",
                    ]
                },
                "duration": 60,
                "firmwareassociations": None,
                "name": None,
                "nodes": [
                    "a8-5.grenoble.iot-lab.info",
                    "a8-6.grenoble.iot-lab.info",
                    "a8-7.grenoble.iot-lab.info",
                    "a8-8.grenoble.iot-lab.info",
                    "a8-9.grenoble.iot-lab.info",
                ],
                "profileassociations": None,
                "profiles": None,
                "reservation": None,
                "state": "Running",
                "type": "physical",
            }
        )

        nodes_list_ret = (
            "a8-5.grenoble.iot-lab.info"
            " a8-6.grenoble.iot-lab.info"
            " a8-7.grenoble.iot-lab.info"
            " a8-8.grenoble.iot-lab.info"
            " a8-9.grenoble.iot-lab.info"
        )

        # like iotlab-experiment get --print
        parser = common.base_parser()
        args = ["--jmespath", 'deploymentresults."0"', "--format", '" ".join']
        # No need to add 'exp-cli get -p' function is mocked

        with patch(f"{BUILTIN}.print") as mock_print:
            common.main_cli(function, parser, args)
            mock_print.assert_called_with(nodes_list_ret)


def _greeting(result):
    """A view of the tests"""
    return f"Hello {result['name']}"


class TestOutput(unittest.TestCase):
    """The view of a result on a terminal, its JSON elsewhere"""

    RESULT = {"name": "[red]you"}
    JSON = '{\n    "name": "[red]you"\n}\n'

    def _output(self, args=(), stdout=None, result=None, view=_greeting):
        """What main_cli writes for a command with a view"""

        def command(opts):
            opts.view = view
            return self.RESULT if result is None else result

        stdout = stdout or TtyStringIO()
        with patch("sys.stdout", stdout):
            common.main_cli(command, common.base_parser(), list(args) or ["-u", "me"])
        return stdout.getvalue()

    def test_view_on_a_terminal(self):
        """The text of the view, as it is: no markup of rich"""
        self.assertEqual(self._output(), "Hello [red]you\n")

    def test_json_elsewhere(self):
        """A pipe, a file or $(...) gets the JSON"""
        self.assertEqual(self._output(stdout=StringIO()), self.JSON)

    def test_json_asked(self):
        """--json, --jmespath and --format on a terminal"""
        self.assertEqual(self._output(["--json"]), self.JSON)
        self.assertEqual(self._output(["--jmespath", "name"]), '"[red]you"\n')
        self.assertEqual(self._output(["--format", "len"]), "1\n")

    def test_no_view(self):
        """The JSON for a command without view, as the ones of the other tools"""
        self.assertEqual(self._output(view=None), self.JSON)

    def test_answer_unknown_to_the_view(self):
        """The JSON when the view does not know the answer: the command
        succeeded, on an API of another version"""
        self.assertEqual(self._output(result={"id": 1}), '{\n    "id": 1\n}\n')
        self.assertEqual(self._output(result=["a"]), '[\n    "a"\n]\n')

    def test_no_result(self):
        """Nothing for a command without answer"""

        def command(opts):
            opts.view = _greeting

        with patch("sys.stdout", TtyStringIO()) as stdout:
            common.main_cli(command, common.base_parser(), ["-u", "me"])
        self.assertEqual(stdout.getvalue(), "")

    def test_closed_stdout(self):
        """Nothing is printed, the command succeeded (command >&-)"""

        def command(opts):
            opts.view = _greeting
            return self.RESULT

        with patch("sys.stdout", None):
            common.main_cli(command, common.base_parser(), ["-u", "me"])

    def test_json_after_the_command(self):
        """--json before and after a sub-command"""
        parser = argparse.ArgumentParser(parents=[common.base_parser()])
        subparser = parser.add_subparsers(dest="command").add_parser("get")
        common.add_json_to_commands([subparser])
        for args, expected in (
            (["get"], False),
            (["--json", "get"], True),
            (["get", "--json"], True),
        ):
            self.assertIs(parser.parse_args(args).json_output, expected, args)


class TestNodesGroups(unittest.TestCase):
    """Nodes written as in the -l option"""

    def test_nodes_groups(self):
        """By site and archi, in the order of the sites, archis and numbers"""
        nodes = [
            "m3-12.lille.iot-lab.info",
            "m3-10.grenoble.iot-lab.info",
            "st-lrwan1-5.saclay.iot-lab.info",
            "m3-1.grenoble.iot-lab.info",
            "a8-3.grenoble.iot-lab.info",
            "m3-2.grenoble.iot-lab.info",
        ]
        self.assertEqual(
            [str(group) for group in common.nodes_groups(nodes)],
            [
                "grenoble,a8,3",
                "grenoble,m3,1-2+10",
                "lille,m3,12",
                "saclay,st-lrwan1,5",
            ],
        )

    def test_other_names(self):
        """A name that is not the one of a node, as the sites of the scripts"""
        groups = common.nodes_groups(["grenoble.iot-lab.info", "m3-1.lille.iotlab"])
        self.assertEqual(
            [str(group) for group in groups], ["grenoble.iot-lab.info", "lille,m3,1"]
        )
        self.assertEqual(common.nodes_groups([]), [])

    def test_domain_with_a_number(self):
        """The site is the one of the node, whatever the domain"""
        groups = common.nodes_groups(["st-lrwan1-5.saclay.testbed-2.example.org"])
        self.assertEqual([str(group) for group in groups], ["saclay,st-lrwan1,5"])


class TestNodeSelectionParser(unittest.TestCase):
    """Test the common '-l' '-e' options node selection parser"""

    def tearDown(self):
        api_mock_stop()

    @patch("iotlabcli.parser.common._get_experiment_nodes_list")
    def test_list_nodes(self, g_nodes_list):
        """Run the different list_nodes cases"""
        api = api_mock()
        g_nodes_list.return_value = [
            "m3-1.grenoble.iot-lab.info",
            "m3-2.grenoble.iot-lab.info",
            "m3-3.grenoble.iot-lab.info",
            "m3-1.strasbourg.iot-lab.info",
            "m3-2.strasbourg.iot-lab.info",
            "m3-3.strasbourg.iot-lab.info",
        ]

        nodes_ll = [
            ["m3-1.grenoble.iot-lab.info", "m3-2.grenoble.iot-lab.info"],
            ["m3-1.strasbourg.iot-lab.info", "m3-2.strasbourg.iot-lab.info"],
        ]

        # No nodes provided => all nodes, no external requests
        res = common.list_nodes(api, 123)
        self.assertEqual(res, [])
        self.assertFalse(g_nodes_list.called)

        # Normal case, no external requests, only list of all provided nodes
        res = common.list_nodes(api, 123, nodes_ll=nodes_ll)
        self.assertEqual(
            res,
            [
                "m3-1.grenoble.iot-lab.info",
                "m3-2.grenoble.iot-lab.info",
                "m3-1.strasbourg.iot-lab.info",
                "m3-2.strasbourg.iot-lab.info",
            ],
        )
        self.assertFalse(g_nodes_list.called)

        res = common.list_nodes(api, 123, excl_nodes_ll=nodes_ll)
        self.assertEqual(
            res, ["m3-3.grenoble.iot-lab.info", "m3-3.strasbourg.iot-lab.info"]
        )
        self.assertTrue(g_nodes_list.called)

    def test__get_experiment_nodes_list(self):
        """Run get_experiment_nodes_list"""
        api = api_mock(
            ret={
                "items": [
                    {"network_address": "m3-1.grenoble.iot-lab.info"},
                    {"network_address": "m3-2.grenoble.iot-lab.info"},
                    {"network_address": "m3-3.grenoble.iot-lab.info"},
                ]
            }
        )
        # pylint: disable=protected-access
        self.assertEqual(
            common._get_experiment_nodes_list(api, 3),
            [
                "m3-1.grenoble.iot-lab.info",
                "m3-2.grenoble.iot-lab.info",
                "m3-3.grenoble.iot-lab.info",
            ],
        )

    @patch("iotlabcli.parser.common.check_site_with_server")
    def test_nodes_list_from_str(self, _):
        """Run error case from test_nodes_list_from_str invalid string"""

        self.assertRaises(
            argparse.ArgumentTypeError,
            common.nodes_list_from_str,
            "grenoble,m3_no_numbers",
        )


class TestSiteChecking(unittest.TestCase):
    """Test site checking functions."""

    def setUp(self):
        nodes_list = patch("iotlabcli.parser.common.sites_list").start()
        nodes_list.return_value = ["grenoble", "strasbourg", "lille"]

    def tearDown(self):
        patch.stopall()

    def test_check_site_with_server(self):
        """Test check_site_with_server."""
        common.check_site_with_server("grenoble")

        # Invalid site
        self.assertRaises(
            argparse.ArgumentTypeError, common.check_site_with_server, "unknown"
        )

        # sites list can be provided
        common.check_site_with_server("strasourg", ["gre", "strasourg", "lil"])

    def test_site_with_domain_checked(self):
        """Test site_with_domain_checked."""
        self.assertEqual(
            common.site_with_domain_checked("grenoble"), "grenoble.iot-lab.info"
        )

        self.assertRaises(
            argparse.ArgumentTypeError, common.site_with_domain_checked, "unknown"
        )

        # Override 'domain'
        ret = common.site_with_domain_checked("grenoble", domain="localhost")
        self.assertEqual(ret, "grenoble.localhost")

    @patch.dict(os.environ, {"IOTLAB_DOMAIN": "iotlab.internal"})
    def test_domain_from_environment(self):
        """IOTLAB_DOMAIN replaces iot-lab.info in the sites and nodes"""
        self.assertEqual(common.domain_dns(), "iotlab.internal")
        self.assertEqual(
            common.site_with_domain_checked("grenoble"), "grenoble.iotlab.internal"
        )
        self.assertEqual(
            common.nodes_list_from_info("local", "custom", "1-2"),
            ["custom-1.local.iotlab.internal", "custom-2.local.iotlab.internal"],
        )


class TestHelpAction(unittest.TestCase):
    """Test HelpAction class."""

    def test_help_action(self):
        """Test HelpAction method to add help."""
        parser = argparse.ArgumentParser(add_help=True)
        help_msg = "Super Help Message for test.\n"
        common.HelpAction.add_help(parser, "--help-test", "help to test", help_msg)

        with patch("sys.stdout", StringIO()) as stdout:
            # Test Help
            self.assertRaises(SystemExit, parser.parse_args, ["--help"])
            output = stdout.getvalue()
            self.assertTrue(output.startswith("usage:"))
            self.assertTrue(output.endswith("  --help-test  help to test\n"))

        with patch("sys.stdout", StringIO()) as stdout:
            # Test custom help
            self.assertRaises(SystemExit, parser.parse_args, ["--help-test"])
            self.assertEqual(stdout.getvalue(), help_msg)
