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

"""Profile parser"""

import argparse
import getpass
import json
import sys
from argparse import ArgumentParser, RawTextHelpFormatter
from typing import Any

from iotlabcli import auth, helpers, rest
from iotlabcli.parser import common, help_msgs, views
from iotlabcli.profile import ProfileA8, ProfileCustom, ProfileM3

PROFILE_PARSER = """

iotlab-profile command-line manage profiles experimentation :
store you favourite profiles configuration with combination
of a power supply mode and an automatic measure configuration
(e.g. consumption, radio, ...)

"""


# What a person sees of the results of the commands
VIEWS: dict[str, common.View] = {
    "addm3": views.profile_saved,
    "adda8": views.profile_saved,
    "addcustom": views.profile_saved,
    "load": views.profile_saved,
}


def parse_options() -> ArgumentParser:
    """Handle iotlab-profile command-line opts with argparse"""
    parent_parser = common.base_parser()
    # We create top level parser
    parser = argparse.ArgumentParser(
        description=PROFILE_PARSER,
        parents=[parent_parser],
        epilog=help_msgs.PARSER_EPILOG.format(cli="profile", option="add"),
        formatter_class=RawTextHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command")
    subparsers.required = True  # not required by default in Python3

    #
    # m3 profile
    #
    add_m3_parser = subparsers.add_parser(
        "addm3",
        help="add m3 user profile",
        epilog=help_msgs.ADD_EPILOG_M3_A8.format(cmd="addm3", archi="m3"),
        formatter_class=RawTextHelpFormatter,
    )
    add_m3_a8_parser("M3", add_m3_parser)

    #
    # a8 profile
    #
    add_a8_parser = subparsers.add_parser(
        "adda8",
        help="add a8 user profile",
        epilog=help_msgs.ADD_EPILOG_M3_A8.format(cmd="adda8", archi="a8"),
        formatter_class=RawTextHelpFormatter,
    )
    add_m3_a8_parser("A8", add_a8_parser)

    add_custom_parser = subparsers.add_parser(
        "addcustom",
        help="add custom user profile",
        epilog=help_msgs.ADD_EPILOG_M3_A8.format(cmd="addcustom", archi="custom"),
        formatter_class=RawTextHelpFormatter,
    )
    add_m3_a8_parser("CUSTOM", add_custom_parser)

    del_parser = subparsers.add_parser("del", help="delete user profile")
    get_parser = subparsers.add_parser("get", help="get user's profile")
    load_parser = subparsers.add_parser("load", help="load user profile")

    # Delete Profile
    del_parser.add_argument("-n", "--name", required=True, help="profile name")

    # Get Profile
    get_group = get_parser.add_mutually_exclusive_group(required=True)

    get_group.add_argument("-n", "--name", help="profile name")

    get_group.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="print profile's list JSON representation",
    )

    get_parser.add_argument("--archi", help="only list profiles for archi")

    # Load Profile
    load_parser.add_argument(
        "-f",
        "--file",
        dest="path_file",
        required=True,
        help="profile JSON representation path file",
    )

    dest_parser = subparsers.add_parser(
        "destinations",
        help="manage the destinations of the streamed measures",
        description=DESTINATIONS_PARSER,
        formatter_class=RawTextHelpFormatter,
    )
    add_destinations_parser(dest_parser)

    # not the add commands: their --json prints the profile without adding it
    common.add_json_to_commands((del_parser, get_parser, load_parser, dest_parser))

    return parser


DESTINATIONS_PARSER = """
Destinations of the streamed measures: HTTPS endpoints of your own
infrastructure receiving InfluxDB line protocol, e.g.
  https://influx.example.org/api/v2/write?org=<org>&bucket=<bucket> (InfluxDB 2)
  https://vm.example.org/influx/write (VictoriaMetrics)
A profile streams to them with -destinations <name> ... (iotlab, the hosted
database, by default). The secret is read from --secret-file, or asked.
"""


def add_destinations_parser(parser: ArgumentParser) -> None:
    """Subcommands of the streaming destinations"""
    subparsers = parser.add_subparsers(dest="destinations_command")
    subparsers.required = True

    for command, help_msg in (
        ("add", "add a destination"),
        ("update", "replace a destination (secret kept without --secret-file)"),
    ):
        sub = subparsers.add_parser(command, help=help_msg)
        sub.add_argument("-n", "--name", required=True, help="destination name")
        sub.add_argument("-u", "--url", required=True, help="write URL (https://...)")
        sub.add_argument(
            "-a",
            "--auth",
            default="token",
            choices=["none", "token", "bearer", "basic"],
            help="authentication: Authorization header Token, Bearer or Basic "
            "(secret <user>:<password>), token by default",
        )
        sub.add_argument(
            "--secret-file",
            help="file of the secret, - for stdin (asked otherwise)",
        )

    subparsers.add_parser("list", help="list the destinations")
    for command, help_msg in (
        ("del", "delete a destination (refused while a profile uses it)"),
        ("test", "send one test point to a destination"),
    ):
        sub = subparsers.add_parser(command, help=help_msg)
        sub.add_argument("-n", "--name", required=True, help="destination name")

    common.add_json_to_commands(subparsers.choices.values())


def add_m3_a8_parser(node_type: str, subparser: ArgumentParser) -> None:
    """Add options for m3 and a8 parsers as they are the same"""
    node_class = {"M3": ProfileM3, "A8": ProfileA8, "CUSTOM": ProfileCustom}[node_type]

    subparser.add_argument(
        "-n", "--name", dest="name", required=True, help="profile name"
    )

    subparser.add_argument(
        "-p",
        "--power",
        dest="power_mode",
        default="dc",
        help="power mode (dc by default)",
        choices=node_class.choices["power_mode"],
    )

    subparser.add_argument(
        "-j",
        "--json",
        dest="json",
        action="store_true",
        help="print profile JSON representation without add it",
    )

    # Radio configuration
    consumption = subparser.add_argument_group("Consumption measure")

    consumption.add_argument("-current", action="store_true", help="current measure")

    consumption.add_argument("-voltage", action="store_true", help="voltage measure")

    consumption.add_argument("-power", action="store_true", help="power measure")

    consumption.add_argument(
        "-period",
        dest="period",
        type=int,
        choices=node_class.choices["consumption"]["period"],
        help="period measure (us)",
    )

    consumption.add_argument(
        "-avg",
        dest="average",
        type=int,
        choices=node_class.choices["consumption"]["average"],
        help="average measure",
    )

    # Radio configuration
    radio = subparser.add_argument_group("Radio measure mode")

    radio.add_argument(
        "-rssi",
        dest="mode",
        action="store_const",
        const="rssi",
        help="RSSI measure. Configure with `channels`, `num` and `rperiod`",
    )

    radio.add_argument(
        "-sniffer",
        dest="mode",
        action="store_const",
        const="sniffer",
        help="Radio Sniffer. Configure one channel with `channels`.",
    )

    radio_cfg = subparser.add_argument_group("Radio measure config")

    radio_cfg.add_argument(
        "-channels",
        dest="channels",
        nargs="+",
        type=int,
        choices=node_class.choices["radio"]["channels"],
        metavar="{11..26}",
        help="List of channels (11 to 26)",
    )

    radio_cfg.add_argument(
        "-num",
        dest="num_per_channel",
        type=int,
        metavar="{0..255}",
        choices=node_class.choices["radio"]["num_per_channel"],
        help="Number of measure by channel, if multiple channels supplied",
    )

    radio_cfg.add_argument(
        "-rperiod",
        dest="rperiod",
        type=int,
        choices=node_class.choices["radio"]["period"],
        metavar="{1..65535}",
        help="period measure",
    )

    # Measures outputs
    outputs = subparser.add_argument_group("Measures outputs")

    outputs.add_argument(
        "-outputs",
        dest="outputs",
        nargs="+",
        choices=node_class.choices["outputs"],
        help="files (oml, jsonl) and streaming of the measures (oml by default)",
    )

    outputs.add_argument(
        "-stream-period",
        dest="stream_period",
        type=int,
        choices=node_class.choices["stream_period"],
        metavar="{0..3600000}",
        help="streamed consumption mean period (ms, 0: no downsampling)",
    )

    outputs.add_argument(
        "-streams",
        dest="streams",
        nargs="+",
        choices=node_class.choices["streams"],
        help="streamed measures (all by default)",
    )

    outputs.add_argument(
        "-destinations",
        dest="destinations",
        nargs="+",
        metavar="NAME",
        help="destinations of the streamed measures: iotlab (hosted database, "
        "the default) and your destinations (iotlab-profile destinations)",
    )

    # GPIO events
    events = subparser.add_argument_group("GPIO events")

    events.add_argument(
        "-gpios",
        dest="gpios",
        nargs="+",
        metavar="NAME",
        help="events of these GPIO lines of the nodes (node property gpio)",
    )


def _m3_a8_profile(opts: argparse.Namespace, node_class: type) -> Any:
    """Create a node_class profile from namespace object"""
    profile = node_class(profilename=opts.name, power=opts.power_mode)
    profile.set_consumption(
        period=opts.period,
        average=opts.average,
        power=opts.power,
        voltage=opts.voltage,
        current=opts.current,
    )
    profile.set_radio(
        mode=opts.mode,
        channels=opts.channels,
        period=opts.rperiod,
        num_per_channel=opts.num_per_channel,
    )
    profile.set_outputs(
        outputs=opts.outputs,
        stream_period=opts.stream_period,
        streams=opts.streams,
        destinations=opts.destinations,
    )
    profile.set_events(gpios=opts.gpios)
    return profile


def _m3_profile(opts: argparse.Namespace) -> Any:
    """Create a m3 profile from namespace object"""
    return _m3_a8_profile(opts, ProfileM3)


def _a8_profile(opts: argparse.Namespace) -> Any:
    """Create a a8 profile from namespace object"""
    return _m3_a8_profile(opts, ProfileA8)


def _custom_profile(opts: argparse.Namespace) -> Any:
    """Create a a8 profile from namespace object"""
    return _m3_a8_profile(opts, ProfileCustom)


def _add_profile(api: Any, profile: Any, json_out: bool = False) -> Any:
    """Add user profile. if json, dump json dict to stdout"""
    if json_out:
        return profile

    return api.add_profile(profile)


def add_profile_parser(api: Any, opts: argparse.Namespace) -> Any:
    """Add user profile with JSON Encoder serialization object Profile.

    :param api: API Rest api object
    :param opts: command-line parser opts
    :type opts:  Namespace object with opts attribute
    """
    profile_func_d = {
        "addm3": _m3_profile,
        "adda8": _a8_profile,
        "addcustom": _custom_profile,
    }

    if opts.json:
        opts.view = None  # a description to save
    try:
        profile = profile_func_d[opts.command](opts)
        return _add_profile(api, profile, opts.json)
    except AssertionError as err:  # pragma: no cover
        raise ValueError(str(err))


def load_profile_parser(api: Any, opts: argparse.Namespace) -> Any:
    """Load and add user profile description

    :param api: API Rest api object
    :param opts: command-line parser opts
    :type opts: Namespace object with opts attribute
    """
    profile = json.loads(helpers.read_file(opts.path_file))
    return _add_profile(api, profile)


def del_profile_parser(api: Any, opts: argparse.Namespace) -> Any:
    """Delete user profile description

    :param api: API Rest api object
    :param opts: command-line parser opts
    :type opts: Namespace object with opts attribute
    """
    return api.del_profile(opts.name)


def get_profile_parser(api: Any, opts: argparse.Namespace) -> Any:
    """Get user profile description
    _ print JSONObject profile description
    _ print JSONObject profile's list description

    :param api: API Rest api object
    :param opts: command-line parser opts
    :type opts: Namespace object with opts attribute
    """
    assert opts.list or opts.name is not None

    if opts.list:
        opts.view = views.profiles_list
        profile_dict = api.get_profiles(opts.archi)
    else:
        opts.view = views.profile
        profile_dict = api.get_profile(opts.name)

    return profile_dict


def _read_secret(secret_file: str) -> str:
    """Secret from a file, - for stdin"""
    if secret_file == "-":
        return sys.stdin.readline()
    return str(helpers.read_file(secret_file))


def _secret(opts: argparse.Namespace, required: bool) -> str | None:
    """Secret of a destination: --secret-file (- for stdin), or asked;
    never a command-line argument (shell history, process list)"""
    if opts.auth == "none" or (opts.secret_file is None and not required):
        return None
    if opts.secret_file is not None:
        secret = _read_secret(opts.secret_file)
    else:
        secret = getpass.getpass(f"Secret of the destination {opts.name}: ")
    secret = secret.rstrip("\r\n")
    if not secret:
        raise ValueError("Empty secret")
    return secret


def _destination(opts: argparse.Namespace, required_secret: bool) -> dict:
    """Destination of the add and update commands"""
    destination = {"name": opts.name, "url": opts.url, "auth": opts.auth}
    secret = _secret(opts, required=required_secret)
    if secret is not None:
        destination["secret"] = secret
    return destination


def destinations_parser(api: Any, opts: argparse.Namespace) -> Any:
    """Streaming destinations commands

    :param api: API Rest api object
    :param opts: command-line parser opts
    """
    commands = {
        "list": api.get_streaming_destinations,
        "del": lambda: api.del_streaming_destination(opts.name),
        "test": lambda: api.test_streaming_destination(opts.name),
        "add": lambda: api.add_streaming_destination(_destination(opts, True)),
        "update": lambda: api.update_streaming_destination(_destination(opts, False)),
    }
    if opts.destinations_command == "list":
        opts.view = views.destinations_list
    return commands[opts.destinations_command]()


def profile_parse_and_run(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested command"""
    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)

    fct_parser = {
        "addm3": add_profile_parser,
        "adda8": add_profile_parser,
        "addcustom": add_profile_parser,
        "load": load_profile_parser,
        "get": get_profile_parser,
        "del": del_profile_parser,
        "destinations": destinations_parser,
    }[opts.command]

    opts.view = VIEWS.get(opts.command)
    return fct_parser(api, opts)


def main(args: list[str] | None = None) -> None:
    """Main command-line execution loop." """
    args = args or sys.argv[1:]
    parser = parse_options()
    common.main_cli(profile_parse_and_run, parser, args)
