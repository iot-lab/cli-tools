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

"""Experiment parser"""

# pylint: disable=too-many-lines

import argparse
import functools
import os
import re
import sys
import time
from argparse import ArgumentParser, RawTextHelpFormatter
from datetime import datetime
from typing import Any

from iotlabcli import auth, experiment, helpers, recipe, rest
from iotlabcli.parser import common, help_msgs, views, watch

EXPERIMENT_PARSER = """

iotlab-experiment command-line manages experiments on testbed.

"""

# What a person sees of the results of the commands, and of the options of get
VIEWS: dict[str, common.View] = {
    "submit": views.experiment_submitted,
    "load": views.experiment_submitted,
    "reload": views.experiment_submitted,
    "stop": views.experiment_stopped,
    "script": views.scripts_results,
    "check": views.description_checked,
}
GET_VIEWS: dict[str, common.View] = {
    "experiment_list": views.experiments_list,
    "experiments": views.active_experiments,
    "deployment": views.deployment_results,
    "nodes": views.nodes_list,
    "resources": views.nodes_list,
    "nodes_ids": views.experiment_nodes_ids,
    "resources_ids": views.experiment_nodes_ids,
}


def parse_options() -> ArgumentParser:
    """Handle iotlab-experiment command-line options with argparse"""
    parent_parser = common.base_parser()

    # We create top level parser
    parser = ArgumentParser(
        description=EXPERIMENT_PARSER,
        parents=[parent_parser],
        epilog=help_msgs.PARSER_EPILOG.format(cli="experiment", option="submit"),
        formatter_class=RawTextHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command")
    subparsers.required = True  # not required by default in Python3

    # ####### SUBMIT PARSER ###############
    parser_add_submit_subparser(subparsers)

    # ####### SCRIPT PARSER ###############
    parser_add_script_subparser(subparsers)

    # ####### STOP PARSER ###############
    stop_parser = subparsers.add_parser("stop", help="stop user experiment")
    common.add_expid_arg(stop_parser)

    # ####### GET PARSER ###############
    get_parser = subparsers.add_parser(
        "get",
        epilog=help_msgs.GET_EPILOG,
        help="get user's experiment",
        formatter_class=RawTextHelpFormatter,
    )

    common.add_expid_arg(get_parser)

    get_group = get_parser.add_mutually_exclusive_group(required=True)

    get_group.add_argument(
        "-d",
        "--deployment",
        dest="get_cmd",
        action="store_const",
        const="deployment",
        help="get an experiment deployment",
    )

    get_group.add_argument(
        "-n",
        "--nodes",
        dest="get_cmd",
        action="store_const",
        const="nodes",
        help="get an experiment nodes list",
    )
    get_group.add_argument(
        "-ni",
        "--nodes-id",
        dest="get_cmd",
        action="store_const",
        const="nodes_ids",
        help=("get an experiment nodes id list (EXP_LIST format : 1-34+72)"),
    )
    get_group.add_argument(
        "-p",
        "--print",
        dest="get_cmd",
        action="store_const",
        const="",
        help="get an experiment description",
    )
    get_group.add_argument(
        "-a",
        "--archive",
        dest="get_cmd",
        action="store_const",
        const="data",
        help="get an experiment archive (tar.gz)",
    )

    # --list with its options
    get_group.add_argument(
        "-l",
        "--list",
        dest="get_cmd",
        action="store_const",
        const="experiment_list",
        help="get user's experiment list",
    )
    get_group.add_argument(
        "-r",
        "--resources",
        dest="get_cmd",
        action="store_const",
        const="resources",
        help="DEPRECATED: use -n or --nodes option",
    )
    get_group.add_argument(
        "-ri",
        "--resources-id",
        dest="get_cmd",
        action="store_const",
        const="resources_ids",
        help=("DEPRECATED: use -ni or --nodes-id option"),
    )
    get_group.add_argument(
        "-s",
        "--exp-state",
        dest="get_cmd",
        action="store_const",
        const="state",
        help="DEPRECATED: use -p or --print option",
    )
    get_group.add_argument(
        "-st",
        "--start-time",
        dest="get_cmd",
        action="store_const",
        const="start_date",
        help="DEPRECATED: use -p or --print option",
    )
    get_parser.add_argument("--offset", type=int, help="experiment list start index")

    get_parser.add_argument(
        "--limit",
        type=int,
        help=(
            "experiment list maximum length, or lines of nodes shown on a "
            "terminal, all of them with 0 (default on a terminal: "
            f"{views.MAX_LINES}, {views.LIVE_LINES} with --watch)"
        ),
    )

    get_parser.add_argument("--state", help="experiment list state filter")

    get_group.add_argument(
        "-e",
        "--experiments",
        dest="get_cmd",
        action="store_const",
        const="experiments",
        help="get running experiments ids",
    )
    get_parser.add_argument(
        "--active",
        action="store_true",
        default=False,
        help="experiments: include waiting/starting experiments",
    )
    get_parser.add_argument(
        "--watch",
        action="store_true",
        help=(
            "with -p, display the experiment on the terminal until its end, "
            "Ctrl-C to leave"
        ),
    )

    # ####### LOAD PARSER ###############
    load_parser = subparsers.add_parser(
        "load",
        epilog=help_msgs.LOAD_EPILOG,
        help="load and submit user experiment",
        formatter_class=RawTextHelpFormatter,
    )

    _parser_add_recipe_arguments(load_parser)

    # ####### CHECK PARSER ###############
    check_parser = subparsers.add_parser(
        "check",
        epilog=help_msgs.CHECK_EPILOG,
        help="check an experiment description without submitting it",
        formatter_class=RawTextHelpFormatter,
    )
    _parser_add_recipe_arguments(check_parser)

    # ####### RELOAD PARSER ###############
    reload_parser = subparsers.add_parser(
        "reload",
        epilog=help_msgs.RELOAD_EPILOG,
        help="reload user experiment",
        formatter_class=RawTextHelpFormatter,
    )
    common.add_expid_arg(reload_parser, required=True)

    _parser_add_duration_and_reservation(reload_parser, duration_required=False)

    # ####### INFO PARSER ###############
    class DeprecateHelpFormatter(argparse.HelpFormatter):
        """Add drepecate help formatter"""

        def add_usage(self, usage, actions, groups, prefix=None):
            helpers.deprecate_warn_cmd("info", "iotlab-status", 19)
            return super().add_usage(usage, actions, groups, prefix)

    help_msg = "DEPRECATED: use iotlab-status command instead"
    info_parser = subparsers.add_parser(
        "info", help=help_msg, formatter_class=DeprecateHelpFormatter
    )

    info_parser.add_argument(
        "--site",
        action="append",
        dest="info_selection",
        type=lambda x: ("site", x),
        help="nodes list filter by site",
    )
    info_parser.add_argument(
        "--archi",
        action="append",
        dest="info_selection",
        type=lambda x: ("archi", x),
        help="nodes list filter by architecture",
    )
    info_parser.add_argument(
        "--state",
        action="append",
        dest="info_selection",
        type=lambda x: ("state", x),
        help="nodes list filter by state",
    )

    # subcommand
    info_group = info_parser.add_mutually_exclusive_group(required=True)
    info_group.add_argument(
        "-l", "--list", dest="list_id", action="store_false", help="nodes list"
    )
    info_group.add_argument(
        "-li",
        "--list-id",
        dest="list_id",
        action="store_true",
        help=("nodes id list by archi and state (EXP_LIST format : 1-34+72)"),
    )

    # ####### WAIT PARSER ###############
    parser_add_wait_subparser(subparsers, expid_required=False)

    common.add_json_to_commands(subparsers.choices.values())

    return parser


def _parser_add_recipe_arguments(subparser: Any) -> None:
    """Add the '-f' recipe file and '-l' files path arguments of load/check."""
    subparser.add_argument(
        "-f",
        "--file",
        dest="path_file",
        metavar="EXP_FILE",
        required=True,
        help="experiment description file, JSON or YAML (.yaml, .yml)",
    )

    subparser.add_argument(
        "-l",
        "--list",
        metavar="FILEPATH",
        dest="files",
        default=[],
        type=(lambda s: s.split(",")),
        action="append",
        help=(
            "file path for firmware/script/... if not relative to the description file."
        ),
    )


def parser_add_submit_subparser(subparsers: Any) -> None:
    """Add 'submit' subparser and return it."""
    submit_parser = subparsers.add_parser(
        "submit",
        help="submit user experiment",
        epilog=help_msgs.SUBMIT_EPILOG,
        formatter_class=RawTextHelpFormatter,
    )

    print_group = submit_parser.add_mutually_exclusive_group()
    print_group.add_argument(
        "-p",
        "--print",
        "--print-json",
        dest="print_json",
        action="store_true",
        help="print experiment submission (JSON) instead of submitting it",
    )
    print_group.add_argument(
        "--print-yaml",
        dest="print_yaml",
        action="store_true",
        help=(
            "print experiment submission as a YAML recipe instead of submitting "
            "it; files are written relative to the current directory, load "
            "reads them relative to the recipe file; overrides --format and "
            "--jmespath"
        ),
    )

    # General experiment configuration
    conf_parser = submit_parser.add_argument_group("experiment configuration")

    conf_parser.add_argument("-n", "--name", help="experiment name")
    _parser_add_duration_and_reservation(conf_parser, duration_required=True)

    # Resources
    res_parser = submit_parser.add_argument_group("resource configuration")
    res_parser.add_argument(
        "-l",
        "--list",
        action="append",
        dest="nodes_list",
        required=True,
        type=exp_resources_from_str,
        help="experiment list",
    )
    res_parser.add_argument(
        "-s",
        "--site-association",
        action="append",
        type=site_association_from_str,
        help="sites associations",
    )

    # Help messages for resources
    help_parser = submit_parser.add_argument_group("advanced help options")
    common.HelpAction.add_help(
        help_parser,
        "--help-list",
        "show help on --list option",
        help_msgs.SUBMIT_LIST_HELP,
    )
    common.HelpAction.add_help(
        help_parser,
        "--help-site-association",
        "show help on --site-association option",
        help_msgs.SUBMIT_SITE_ASSOC_HELP,
    )


def _parser_add_duration_and_reservation(  # pylint:disable=invalid-name
    subparser: Any, duration_required: bool
) -> None:
    """Add a 'duration' and a 'reservation' argument to subparser.

    :param subparser: subparser instance
    :param duration_required: select if duration is required or optional
    """
    subparser.add_argument(
        "-d",
        "--duration",
        required=duration_required,
        type=int,
        help="experiment duration in minutes",
    )

    subparser.add_argument(
        "-r",
        "--reservation",
        type=int,
        help=("experiment schedule starting : seconds since 1970-01-01 00:00:00 UTC"),
    )


def parser_add_wait_subparser(
    subparsers: Any, expid_required: bool = False
) -> ArgumentParser:
    """Add wait experiment subparser and return it."""
    wait_parser = subparsers.add_parser(
        "wait",
        help="wait user experiment started",
        epilog=help_msgs.WAIT_EPILOG,
        formatter_class=RawTextHelpFormatter,
    )

    common.add_expid_arg(wait_parser, required=expid_required)

    wait_parser.add_argument(
        "--state",
        default="Running",
        help="wait states `State1,State2`, default 'Running'",
    )
    wait_parser.add_argument(
        "--step", default=5, type=int, help="Wait time in seconds between each check"
    )
    wait_parser.add_argument(
        "--timeout",
        default=experiment.WAIT_TIMEOUT_DEFAULT,
        type=float,
        help="Max time to wait in seconds",
    )
    wait_parser.add_argument(
        "--cancel-on-timeout",
        action="store_true",
        help="Cancel experiment if timeout is reached",
    )

    return wait_parser


def parser_add_script_subparser(subparsers: Any) -> ArgumentParser:
    """Add suparser for 'script'."""
    _script_parser = subparsers.add_parser(
        "script",
        help="run script on sites frontends",
        epilog=help_msgs.SCRIPT_EPILOG,
        formatter_class=RawTextHelpFormatter,
    )
    common.add_expid_arg(_script_parser)

    script_group = _script_parser.add_argument_group("Command")
    script_group = script_group.add_mutually_exclusive_group(required=True)

    script_group.add_argument(
        "--run",
        type=run_site_association_from_str,
        metavar=RUN_SITE_ASSOCIATION_METAVAR,
        dest="run_script_site",
        nargs="+",
        help="sites association with 'script'",
    )
    script_group.add_argument(
        "--kill",
        type=common.site_with_domain_checked,
        metavar="site",
        dest="kill_sites",
        nargs="*",
        help="sites list",
    )
    script_group.add_argument(
        "--status",
        type=common.site_with_domain_checked,
        metavar="site",
        dest="status_sites",
        nargs="*",
        help="sites list",
    )
    return _script_parser


def exp_infos_from_str(exp_str: str) -> tuple[Any, dict[str, str]]:
    """Extract nodes and associations."""
    try:
        params = exp_str.split(",")
        nodes, params = _extract_firmware_nodes_list(params)
        associations = _extract_associations(params)
    except ValueError as err:
        raise argparse.ArgumentTypeError(
            f"Invalid arguments in experiment list {exp_str!r}: {err}"
        )

    return nodes, associations


def exp_resources_from_str(exp_str: str) -> dict[str, Any]:
    """Extract an 'experiment.exp_resources' from parameter string.

    Accepted formats:
        + 9,archi=wsn430:cc1101+site=grenoble,tp.hex,battery,mobility=JHall

        + grenoble,m3,1-20,/home/cc1101.hex
        + rocquencourt,a8,1-5,,battery,firmware=a8.elf
    """
    nodes, associations = exp_infos_from_str(exp_str)
    firmware_path = associations.pop("firmware", None)
    profile_name = associations.pop("profile", None)
    return experiment.exp_resources(nodes, firmware_path, profile_name, **associations)


def site_association_from_str(site_assoc_str: str) -> Any:
    """Extract site_association from given string.

    Format is:

        site,name=value
        site1,site2,site3,assoc_name=assoc_value,assoc2=assoc_val2

    Sites validity is checked

    :raises argparse.ArgumentTypeError: on invalid site_assoc_str
    """
    # Decode keywoard associations
    try:
        sites, kwassocs = _args_kwargs(site_assoc_str.split(","))

        # Validate site and add domain
        sites = [common.site_with_domain_checked(site) for site in sites]
        return experiment.site_association(*sites, **kwassocs)
    except ValueError as err:
        raise argparse.ArgumentTypeError(f"Invalid site_association: {err}")


RUN_SITE_ASSOCIATIONS_STR = "script=script_path[,scriptconfig=scriptconfig_path]"
RUN_SITE_ASSOCIATION_METAVAR = f"site,site,{RUN_SITE_ASSOCIATIONS_STR}"


def _run_associations_arg_check(script: str, scriptconfig: str | None = None) -> None:
    # pylint:disable=unused-argument,unnecessary-pass
    """To be used with **associations to check given arguments."""
    pass


def run_site_association_from_str(site_assoc_str: str) -> Any:
    """Extract site_association and verify given associations.

    'script' association is mandatory.
    No other associations allowed.
    """
    site_association = site_association_from_str(site_assoc_str)

    associations = site_association.associations
    try:
        _run_associations_arg_check(**associations)
    except TypeError:
        raise argparse.ArgumentTypeError(
            f"Invalid associations in {site_assoc_str} "
            f"should match {RUN_SITE_ASSOCIATIONS_STR}"
        )

    return site_association


def _valid_param(param: str) -> None:
    """Check parameter are valid for _args_kwargs.

    * no space
    * a name before '='
    """
    if " " in param:
        raise ValueError("no space allowed")
    if param.startswith("="):
        raise ValueError(f"name required for kwarg '{param}'")


def _args_kwargs(params: list[str]) -> tuple[list[str], dict[str, str]]:
    """Separate args and kwargs from params.

    `args` must all be at first and `kwargs` at the end
    Space are forbidden as well as incomplete kwargs without name.

    >>> expected = (['a', 'b', 'c'], {'e': 'f', 'g': 'h'})
    >>> _args_kwargs(['a', 'b', 'c', 'e=f', 'g=h']) == expected
    True

    >>> _args_kwargs(['a', 'b', 'c']) ==  (['a', 'b', 'c'], {})
    True
    >>> _args_kwargs(['e=f', 'g=h']) == ([], {'e': 'f', 'g': 'h'})
    True

    # no value ignored
    >>> _args_kwargs(['e=']) == ([], {})
    True

    >>> _args_kwargs(['a==b']) == ([], {'a': '=b'})
    True

    # Space in value
    >>> _args_kwargs(['val ue'])
    Traceback (most recent call last):
    ValueError: no space allowed

    >>> _args_kwargs(['=f'])
    Traceback (most recent call last):
    ValueError: name required for kwarg '=f'

    # Order not respected
    >>> _args_kwargs(['e=f', 'a'])
    Traceback (most recent call last):
    ValueError: got argument after keyword argument
    >>> _args_kwargs(['a', 'e=f', 'b'])
    Traceback (most recent call last):
    ValueError: got argument after keyword argument

    >>> _args_kwargs(['e=f', 'e=i'])
    Traceback (most recent call last):
    ValueError: keyword argument "e" specified multiple times

    :returns: (`args`, `kwargs`)
    """
    args, kwargs = [], {}

    _check_args_then_kwargs(params)

    for param in params:
        _valid_param(param)
        if "=" in param:
            # Parsing kwargs
            key, value = param.split("=", 1)
            _add_key_value(kwargs, key, value)
        else:
            # Parsing args
            args.append(param)

    return args, kwargs


def _check_args_then_kwargs(params: list[str]) -> None:
    """Check that args are first, and then kwargs only."""
    is_kwargs = ["=" in param for param in params]
    # Should be many False then many True
    if is_kwargs != sorted(is_kwargs):
        raise ValueError("got argument after keyword argument")


def _add_key_value(kwargs: dict[str, str], key: str, value: str = "") -> None:
    """Add `key`,`value` if value is not empty.

    Raise an error if key exists.
    """
    error = 'keyword argument "%s" specified multiple times'
    if key in kwargs:
        raise ValueError(error % key)
    if value:
        kwargs[key] = value


def _submit_args_to_dict(firmware: str = "", profile: str = "") -> dict[str, str]:
    """Return kwargs for this arguments. Remove empty values"""
    kwargs = {}
    if firmware:
        kwargs["firmware"] = firmware
    if profile:
        kwargs["profile"] = profile
    return kwargs


def _merge_assocs_args_d_kwargs(
    args_dict: dict[str, str], kwargs: dict[str, str]
) -> dict[str, str]:
    """Merge args_dict and kwargs. Detect duplicate keys."""

    error_str = 'Association "%s" provided by argument and keyword argument'
    for key in args_dict:
        if key in kwargs:
            raise ValueError(error_str % key)

    merged = {}
    merged.update(args_dict)
    merged.update(kwargs)
    return merged


SUBMIT_ASSOC_ARGS_KWARGS = "[firmware][,profile][,assoc=value][,assoc=...]"


# Open Linux image of the user, OCI reference [registry/]path[:tag][@sha256:digest]
IMAGE_NAME_RE = re.compile(
    r"^(?:[a-z0-9.-]+(?::[0-9]+)?/)?"
    r"[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*"
    r"(?::[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?(?:@sha256:[0-9a-f]{64})?$"
)


YOCTO_DISTRO_RE = re.compile(r"^[a-z][a-z0-9]*$")


def _check_image(image: str) -> str:
    """Check the image association value and return it normalized.

    Values: 'default', 'yocto:<distro>', 'oci', 'oci:<reference>'. A bare OCI
    reference is deprecated, it is read as 'oci:<reference>' (write
    'oci:<reference>' if the Docker Hub repository is named oci or yocto).

    >>> _check_image("default")
    'default'

    >>> _check_image("yocto:dunfell")
    'yocto:dunfell'
    >>> _check_image("oci")
    'oci'
    >>> _check_image("oci:docker.io/jdoe/orin-ros:1.0")
    'oci:docker.io/jdoe/orin-ros:1.0'
    >>> _check_image("yocto:")
    Traceback (most recent call last):
    ValueError: Invalid image 'yocto:', expected yocto:<distro>, oci or oci:<reference>
    >>> _check_image("Bad")
    Traceback (most recent call last):
    ValueError: Invalid image 'Bad', expected yocto:<distro>, oci or oci:<reference>
    """
    if image in ("default", "oci"):
        return image
    if image.startswith("yocto:"):
        return _check_yocto_image(image)
    return _check_oci_image(image)


IMAGE_EXPECTED = "yocto:<distro>, oci or oci:<reference>"


def _invalid_image(image: str) -> ValueError:
    """Error for an invalid image value, the value cut to 100 characters."""
    shown = image if len(image) <= 100 else image[:100] + "..."
    return ValueError(f"Invalid image {shown!r}, expected {IMAGE_EXPECTED}")


def _check_yocto_image(image: str) -> str:
    """Check a 'yocto:<distro>' image value."""
    if not YOCTO_DISTRO_RE.match(image[len("yocto:") :]):
        raise _invalid_image(image)
    return image


def _check_oci_image(image: str) -> str:
    """Check an 'oci:<reference>' value or a bare reference (deprecated)."""
    bare = not image.startswith("oci:")
    reference = image if bare else image[len("oci:") :]
    if len(reference) > 255 or not IMAGE_NAME_RE.match(reference):
        raise _invalid_image(image)
    if bare:
        print(
            f"Warning: image={image} is deprecated, use image=oci:{image}",
            file=sys.stderr,
        )
    return f"oci:{reference}"


def _extract_associations(params: list[str]) -> dict[str, str]:
    """Extract 'associations'.

    Firmware, profile at positional args then keyword arguments.
    :raises ValueError: on invalid input.
    """
    args, kwargs = _args_kwargs(params)
    try:
        args_dict = _submit_args_to_dict(*args)
    except TypeError:
        raise ValueError(
            f"Invalid positional arguments, should be {SUBMIT_ASSOC_ARGS_KWARGS}"
        )
    associations = _merge_assocs_args_d_kwargs(args_dict, kwargs)
    if "image" in associations:
        associations["image"] = _check_image(associations["image"])

    return associations


def get_alias_properties(properties_str: str) -> tuple[str, str, str | None]:
    """Extract nodes selection properties from given properties_str

    >>> get_alias_properties("site=grenoble+archi=wsn430:cc1101+mobile=True")
    ('grenoble', 'wsn430:cc1101', 'True')

    >>> get_alias_properties("site=strasbourg+archi=m3:at86rf231")
    ('strasbourg', 'm3:at86rf231', None)

    >>> get_alias_properties("site=strasbourg")
    Traceback (most recent call last):
    ValueError: Properties should be "archi", "site" and optional "mobile".

    >>> inval_prop = "site=strasbourg+archi=val+uknown=test"
    >>> get_alias_properties(inval_prop)
    Traceback (most recent call last):
    ValueError: Properties should be "archi", "site" and optional "mobile".
    """
    properties_dict = _properties_str_to_dict(properties_str)

    try:
        properties = _alias_properties_from_kwargs(**properties_dict)
    except TypeError:
        raise ValueError('Properties should be "archi", "site" and optional "mobile".')

    # Forward check if there are more properties
    site, archi, mobile = properties

    return site, archi, mobile


def _alias_properties_from_kwargs(
    site: str, archi: str, mobile: str | None = None
) -> tuple[str, str, str | None]:
    """To be used with **properties, checks given keys.

    Returns values.
    """
    return site, archi, mobile


def _properties_str_to_dict(properties_str: str) -> dict[str, str]:
    """Extract a properties string to a dict:

    >>> _properties_str_to_dict('a=1+b=3') == {'a': '1', 'b': '3'}
    True

    >>> _properties_str_to_dict('a=1+a=2')
    Traceback (most recent call last):
    ValueError: Property "a" should appear only once

    >>> _properties_str_to_dict('a=+b=2')
    Traceback (most recent call last):
    ValueError: Invalid empty value for property "a"
    """
    properties = [p.split("=", 1) for p in properties_str.split("+")]

    prop_dict = {}

    for key, value in properties:
        if key in prop_dict:
            raise ValueError(f'Property "{key}" should appear only once')
        if value == "":
            raise ValueError(f'Invalid empty value for property "{key}"')
        prop_dict[key] = value

    return prop_dict


def mobile_from_mobile_str(mobile_str: str | None = None) -> bool:
    """Return the value to put in experiment json from mobile_str.

    >>> mobile_from_mobile_str(None)
    False

    >>> mobile_from_mobile_str('true')
    True
    >>> mobile_from_mobile_str('True')
    True

    >>> mobile_from_mobile_str('false')
    False

    >>> mobile_from_mobile_str('1')
    True
    >>> mobile_from_mobile_str('0')
    False

    >>> mobile_from_mobile_str('invalid_value')
    Traceback (most recent call last):
    ValueError: Invalid 'mobile' property: %r. Should be in 'true|false|0|1'
    """
    mobile_str = mobile_str or "False"

    for convert_fct in (_mobile_str_true_false, _mobile_str_as_bool):
        try:
            return convert_fct(mobile_str)
        except (KeyError, ValueError):
            pass

    raise ValueError("Invalid 'mobile' property: %r. Should be in 'true|false|0|1'")


def _mobile_str_true_false(mobile_str: str) -> bool:
    """Try checking for 'true', 'false' in any case."""
    mobile_str = mobile_str.title()  # upper first letter
    return {"True": True, "False": False}[mobile_str]


def _mobile_str_as_bool(mobile_str: str) -> bool:
    """Try converting to an int-bool."""
    return bool(int(mobile_str))


def _extract_firmware_nodes_list(param_list: list[str]) -> tuple[Any, list[str]]:
    """
    Extract a firmware nodes list from param_list
    param_list is modified by the function call
    :param param_list: can have following formats
        * ['9', 'archi=wsn430:cc1101+site=grenoble', ...]  Alias type
        * ['grenoble', 'm3', '1-4+8-12+7', ...]  Physical type
    """

    # list in iotlab-experiment (alias or physical)
    if param_list[0].isdigit():  # alias selection
        # extract parameters
        nb_nodes, properties_str = param_list[0:2]
        param_list = param_list[2:]

        # parse parameters
        site, archi, _mobile = get_alias_properties(properties_str)
        mobile = mobile_from_mobile_str(_mobile)
        nodes = experiment.AliasNodes(int(nb_nodes), site, archi, mobile)
    else:  # physical selection
        # extract parameters
        site, archi, nodes_str = param_list[0:3]
        param_list = param_list[3:]

        # parse parameters
        nodes = common.nodes_list_from_info(site, archi, nodes_str)
    common.check_site_with_server(site)
    return nodes, param_list


def submit_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' and execute requested 'submit' command"""
    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)

    typed = _typed_files(opts)

    result = experiment.submit_experiment(
        api,
        opts.name,
        opts.duration,
        opts.nodes_list,
        opts.reservation,
        opts.print_json or opts.print_yaml,
        opts.site_association,
    )

    if opts.print_json or opts.print_yaml:
        opts.view = None  # a description to save
    if opts.print_yaml:
        # the recipe keeps the paths given to submit, not the submitted names
        paths = {assocs[key]: os.path.normpath(path) for assocs, key, path in typed}
        opts.format = functools.partial(recipe.yaml_dumps, files=paths)
    return result


def _typed_files(opts: argparse.Namespace) -> list[tuple[dict, str, str]]:
    """(associations, key, path as typed) of the firmwares and the scripts of
    'submit': submit_experiment replaces the path by the submitted name."""
    typed = [
        (res, "firmware", res["firmware"])
        for res in opts.nodes_list
        if res.get("firmware") is not None
    ]
    for site_assoc in opts.site_association or []:
        assocs = site_assoc.associations
        typed += [
            (assocs, key, assocs[key])
            for key in experiment.SITE_ASSOCIATIONS_FILE_ASSOCS
            if key in assocs
        ]
    return typed


def script_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' and execute requestes 'run' command."""
    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)
    exp_id = helpers.get_current_experiment(api, opts.experiment_id)

    command, options = _script_command_options(opts)

    return experiment.script_experiment(api, exp_id, command, *options)


def _script_command_options(opts: argparse.Namespace) -> tuple[str, list[Any]]:
    """Extract `command` and `options` from argparse 'opts'."""
    if opts.run_script_site is not None:
        command = "run"
        options = opts.run_script_site
    elif opts.kill_sites is not None:
        command = "kill"
        options = opts.kill_sites
    elif opts.status_sites is not None:
        command = "status"
        options = opts.status_sites
    else:  # pragma: no cover
        raise ValueError("Unknown request")

    return command, options


def stop_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'stop' command"""
    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)
    exp_id = helpers.get_current_experiment(api, opts.experiment_id)

    return experiment.stop_experiment(api, exp_id)


def get_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'get' command"""

    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)
    if opts.watch:
        return _watch_experiment(api, opts)

    opts.view = GET_VIEWS.get(opts.get_cmd)
    if opts.view is views.nodes_list:
        opts.view = functools.partial(opts.view, limit=opts.limit)
    elif opts.view is views.experiments_list:
        chosen = opts.limit is not None or opts.offset is not None
        opts.view = functools.partial(opts.view, chosen=chosen)
    return _get_experiment(api, opts)


def _get_experiment(api: Any, opts: argparse.Namespace) -> Any:
    """Get what get_cmd asks"""
    # pylint:disable=no-else-return
    if opts.get_cmd == "experiment_list":
        return experiment.get_experiments_list(
            api, opts.state, opts.limit or 0, opts.offset or 0
        )
    elif opts.get_cmd in ("start_date", "state"):
        return _get_experiment_attr(api, opts)
    elif opts.get_cmd == "experiments":
        return experiment.get_active_experiments(api, running_only=not opts.active)
    else:
        return _get_one_experiment(api, opts)


def _watch_experiment(api: Any, opts: argparse.Namespace) -> None:
    """Display the given experiment until its end, or the current one"""
    if opts.get_cmd != "":
        raise ValueError("--watch goes with -p/--print")
    if watch.in_notebook():
        raise ValueError(
            "--watch needs a terminal, not a notebook cell"
            " (JupyterLab: File > New > Terminal)"
        )
    if not (common.on_terminal(opts) and watch.can_display()):
        raise ValueError("--watch needs a terminal, and no --json nor query")
    exp_id = helpers.get_current_experiment(api, opts.experiment_id, running_only=False)
    watch.watch_experiment(api, exp_id, opts.limit)


def _get_one_experiment(api: Any, opts: argparse.Namespace) -> Any:
    """What get_cmd asks of the given experiment, or of the running one"""
    exp_id = helpers.get_current_experiment(api, opts.experiment_id)
    result = experiment.get_experiment(api, exp_id, _deprecate_cmd(opts.get_cmd))

    if opts.get_cmd == "data":
        opts.view = functools.partial(views.experiment_archive, exp_id)
    if opts.get_cmd == "" and common.on_terminal(opts):
        opts.view = functools.partial(
            views.experiment_details,
            deployment=watch.deployment(api, result),
            limit=opts.limit,
        )
    return result


def _deprecate_cmd(cmd: str) -> str:
    if cmd == "resources":
        new_cmd = "nodes"
        helpers.deprecate_warn_cmd(cmd, new_cmd, 10)
        return new_cmd
    if cmd == "resources_ids":
        helpers.deprecate_warn_cmd("resources-id", "nodes-ids", 10)
        return "nodes_ids"
    return cmd


def _get_experiment_attr(api: Any, opts: argparse.Namespace) -> dict[str, Any]:
    """Return start_time or state experiment attribute with old api format"""
    assert opts.get_cmd in (
        "state",
        "start_date",
    )
    exp_id = helpers.get_current_experiment(api, opts.experiment_id, running_only=False)
    ret = experiment.get_experiment(api, exp_id, "")
    if opts.get_cmd == "state":
        helpers.deprecate_warn_cmd("exp-state", "print", 9)
        return {opts.get_cmd: ret[opts.get_cmd]}
    helpers.deprecate_warn_cmd("start-time", "print", 9)
    # start_date option
    utc_date = datetime.strptime(ret[opts.get_cmd], "%Y-%m-%dT%H:%M:%SZ")
    timestamp = (utc_date - datetime(1970, 1, 1)).total_seconds()
    local_date = time.ctime(timestamp) if timestamp else "Unknown"
    return {"start_time": int(timestamp), "local_date": local_date}


def load_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'load' command"""

    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)
    files = helpers.flatten_list_list(opts.files)
    return experiment.load_experiment(api, opts.path_file, files)


def check_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'check' command"""
    files = helpers.flatten_list_list(opts.files)
    return recipe.check(opts.path_file, files)


def reload_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'reload' command."""
    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)
    return experiment.reload_experiment(
        api, opts.experiment_id, opts.duration, opts.reservation
    )


def info_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'info' command"""
    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)

    helpers.deprecate_warn_cmd("info", "iotlab-status", 7)
    selection = dict(opts.info_selection or ())
    return experiment.info_experiment(api, opts.list_id, **selection)


def wait_experiment_parser(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested 'wait' command"""

    user, passwd = auth.get_user_credentials(opts.username, opts.password)
    api = rest.Api(user, passwd)

    exp_id = helpers.get_current_experiment(api, opts.experiment_id, running_only=False)
    wait = functools.partial(
        experiment.wait_experiment,
        api,
        exp_id,
        opts.state,
        opts.step,
        opts.timeout,
        opts.cancel_on_timeout,
    )
    if common.on_terminal(opts):
        return watch.wait_experiment(api, exp_id, wait)

    sys.stderr.write(f"Waiting that experiment {exp_id} gets in state {opts.state}\n")
    return wait()


def experiment_parse_and_run(opts: argparse.Namespace) -> Any:
    """Parse namespace 'opts' object and execute requested command
    Return result object
    """
    command = {
        "submit": submit_experiment_parser,
        "script": script_parser,
        "stop": stop_experiment_parser,
        "get": get_experiment_parser,
        "load": load_experiment_parser,
        "check": check_experiment_parser,
        "reload": reload_experiment_parser,
        "info": info_experiment_parser,
        "wait": wait_experiment_parser,
    }[opts.command]

    opts.view = VIEWS.get(opts.command)
    return command(opts)


def main(args: list[str] | None = None) -> None:
    """Main command-line execution loop."""
    args = args or sys.argv[1:]
    parser = parse_options()
    common.main_cli(experiment_parse_and_run, parser, args)
