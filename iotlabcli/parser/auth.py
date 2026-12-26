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

"""Authentication parser"""

import argparse
import contextlib
import getpass
import json
import re
import socket
import sys
from argparse import ArgumentParser, RawTextHelpFormatter
from collections.abc import Generator
from datetime import date, datetime, timezone
from typing import Any
from urllib.error import HTTPError

from iotlabcli import auth
from iotlabcli.parser import common, help_msgs, views

AUTH_PARSER = """

iotlab-auth command-line stores your credentials.
With your login and password, it creates a personal token of the
IoT-LAB API and stores it in the file .iotlabrc of your home directory
instead of the password (the password only on an API without tokens).
The IOTLAB_TOKEN environment variable overrides this file.

"""

DEFAULT_SCOPES = "read,experiments,profiles,firmwares,streaming"
DEFAULT_EXPIRES = "1y"
_DURATIONS = ("7d", "30d", "90d", "1y", "never")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
WRONG_PASSWORD = "Wrong login:password"
NO_TOKENS = "tokens are not available on this API, password stored"
# answers of an API without personal tokens (the Java 1.0 API: a 500
# with an HTML body)
_NO_TOKENS_CODES = (404, 405, 503)


def scopes_list(value: str) -> list[str]:
    """Comma separated scopes

    >>> scopes_list("read, experiments")
    ['read', 'experiments']
    """
    scopes = [scope.strip() for scope in value.split(",") if scope.strip()]
    if not scopes:
        raise argparse.ArgumentTypeError("no scope given")
    return scopes


def expires_value(value: str) -> str:
    """7d, 30d, 90d, 1y, never or a YYYY-MM-DD date

    >>> expires_value("30d")
    '30d'
    """
    if value in _DURATIONS:
        return value
    day = _expires_date(value)
    # the token expires at the end of that day, UTC
    if day < datetime.now(timezone.utc).date():
        raise argparse.ArgumentTypeError(f"invalid value {value!r}: the date is past")
    return value


def _expires_date(value: str) -> date:
    """The date of a YYYY-MM-DD --expires value"""
    try:
        if not _DATE.fullmatch(value):
            raise ValueError(value)
        return date.fromisoformat(value)
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"invalid value {value!r}: 7d, 30d, 90d, 1y, never or YYYY-MM-DD"
        )


def default_token_name() -> str:
    """Name of a new token: the host name, 'frontend <site>' on an SSH
    frontend (<site>.<domain>)"""
    host = socket.gethostname().split(".")[0]
    if not host:
        return "iotlabcli"
    if socket.getfqdn() == f"{host}.{common.domain_dns()}":
        return f"frontend {host}"
    return host


def parse_options() -> ArgumentParser:
    """Handle iotlab-auth command-line options with argparse"""
    parent_parser = common.base_parser()
    # We create top level parser
    parser = argparse.ArgumentParser(
        parents=[parent_parser],
        formatter_class=RawTextHelpFormatter,
        description=AUTH_PARSER,
        epilog=help_msgs.AUTH_EPILOG,
    )

    parser.add_argument(
        "-k",
        "--add-ssh-key",
        dest="add_key",
        action="store_true",
        help="add user's ssh public key to iot-lab account",
    )
    parser.add_argument(
        "-i",
        "--identity-file",
        dest="identity_file",
        default=auth.IDENTITY_FILE,
        help="specify ssh identity file to use",
    )
    parser.add_argument(
        "-l",
        "--list-ssh-keys",
        dest="list_keys",
        action="store_true",
        help="list ssh keys configured on IoT-LAB account",
    )
    _add_token_arguments(parser)

    return parser


def _add_token_arguments(parser: ArgumentParser) -> None:
    """Options of the personal tokens"""
    group = parser.add_argument_group("Personal token")
    group.add_argument("--name", help="name of the new token, default the host name")
    group.add_argument(
        "--scopes",
        type=scopes_list,
        default=scopes_list(DEFAULT_SCOPES),
        help=f"comma separated scopes of the new token, default {DEFAULT_SCOPES}",
    )
    group.add_argument(
        "--expires",
        type=expires_value,
        default=DEFAULT_EXPIRES,
        help="expiry of the new token: 7d, 30d, 90d, 1y, YYYY-MM-DD or never,"
        f" default {DEFAULT_EXPIRES}",
    )
    actions = group.add_mutually_exclusive_group()
    actions.add_argument(
        "--token",
        dest="token_value",
        metavar="TOKEN",
        nargs="?",
        const="",
        help="store a token created in the web portal: asked without a"
        " value, read from stdin with '-'",
    )
    actions.add_argument(
        "--list-tokens",
        action="store_true",
        help="list your tokens (asks your password)",
    )
    actions.add_argument(
        "--revoke", metavar="JTI", help="revoke a token by its id (asks your password)"
    )
    actions.add_argument(
        "--logout",
        action="store_true",
        help="revoke the stored token and remove the credentials file",
    )


def _error_body(err: HTTPError) -> Any:
    """JSON body of an HTTP error, None when it is not JSON (an HTML page)"""
    try:
        return json.loads(err.msg)
    except (TypeError, ValueError):
        return None


def _error_detail(body: Any) -> str:
    """The 'detail' of a FastAPI error: a message, or the messages of a
    validation error"""
    detail = body.get("detail") if isinstance(body, dict) else None
    if isinstance(detail, list):
        return "; ".join(
            str(item.get("msg", item)) if isinstance(item, dict) else str(item)
            for item in detail
        )
    return "" if detail is None else str(detail)


def _error_message(err: HTTPError, messages: dict[int, str]) -> str:
    """A one line message of an HTTP error, never its HTML body"""
    if err.code == 429:
        retry = (err.headers or {}).get("Retry-After", "60")
        return f"Too many logins, retry in {retry} seconds"
    if err.code in messages:
        return messages[err.code]
    detail = _error_detail(_error_body(err))
    return f"HTTP Error {err.code}: {detail}" if detail else f"HTTP Error {err.code}"


@contextlib.contextmanager
def _http_errors(messages: dict[int, str]) -> Generator[None, None, None]:
    """HTTP errors of the token requests as RuntimeError messages"""
    try:
        yield
    except HTTPError as err:
        raise RuntimeError(_error_message(err, messages))


def _tokens_unavailable(err: HTTPError) -> bool:
    """The API has no personal tokens: 404, 405, 503 or a 5xx whose body
    is not JSON"""
    if err.code in _NO_TOKENS_CODES:
        return True
    return err.code >= 500 and _error_body(err) is None


def _stored_token() -> str | None:
    """The token of the rc file, None without one (a password, no file, a
    file of another format)"""
    try:
        _, secret = auth.read_rc_file()
    except ValueError:
        return None
    return secret if isinstance(secret, auth.Token) else None


def _revoke_replaced(previous: str | None, token: str) -> None:
    """The token replaced in the rc file revokes itself; already invalid
    (401) is fine, another failure only warned: the new token is stored"""
    if previous is None or previous == token:
        return
    try:
        _revoke_own_token(previous)
    except (RuntimeError, OSError) as exc:
        print(f"Warning: the previous token is not revoked: {exc}", file=sys.stderr)


def _write_token(login: str, token: str) -> None:
    """Store a token in the rc file, revoke the token it replaces"""
    previous = _stored_token()
    auth.write_token_file(login, token)
    _revoke_replaced(previous, token)


def _store_token_or_password(
    api: auth.Api, request: dict, username: str, password: str
) -> None:
    """Store a new token; the password as before when the API has no
    personal tokens, once checked"""
    try:
        token = api.create_token(request)["token"]
    except HTTPError as err:
        if not _tokens_unavailable(err):
            raise RuntimeError(_error_message(err, {401: WRONG_PASSWORD}))
        with _http_errors({401: WRONG_PASSWORD}):
            api.get_user()
        auth.write_password_file(username, password)
        print(NO_TOKENS, file=sys.stderr)
        return
    login = auth.token_claims(token).get("sub") or username
    _write_token(login, token)


def _create_token(opts: argparse.Namespace) -> str:
    """A token created with the password and stored instead of the
    password; the ssh keys options use the password"""
    password = opts.password or getpass.getpass()
    api = auth.Api(opts.username, password)
    request = {
        "name": opts.name or default_token_name(),
        "scopes": opts.scopes,
        "expires": opts.expires,
    }
    _store_token_or_password(api, request, opts.username, password)
    if opts.list_keys:
        auth.ssh_keys(api=api)
    if opts.add_key:
        try:
            auth.add_ssh_key(opts.identity_file, api=api)
        except ValueError as exc:
            print(exc)
    return "Written"


def _read_token(value: str) -> str:
    """The --token value: asked without echo when empty, a line of stdin
    for '-'"""
    if value == "":
        return getpass.getpass("Token: ").strip()
    if value == "-":
        return sys.stdin.readline().strip()
    return value


def _store_token(token: str) -> str:
    """A token made in the portal, checked with GET /user, then stored; a
    403 is a valid token without the read scope, stored with its sub"""
    if not auth.is_token(token):
        raise ValueError("--token: not an IoT-LAB token")
    login = None
    try:
        login = auth.Api(token=token).get_user().get("login")
    except HTTPError as err:
        if err.code != 403:
            raise RuntimeError(_error_message(err, {401: "Invalid token"}))
    _write_token(login or auth.token_claims(token).get("sub"), token)
    return "Written"


def _manage_tokens(opts: argparse.Namespace) -> Any:
    """List the personal tokens (not the sessions of the portal) or revoke
    a token, with the password"""
    login = opts.username or auth.get_user_credentials()[0]
    if login is None:
        raise RuntimeError("the following arguments are required: -u/--user")
    api = auth.Api(login, opts.password or getpass.getpass())
    messages = {401: WRONG_PASSWORD, 404: "Token not found"}
    with _http_errors(messages):
        if opts.revoke:
            api.revoke_token(opts.revoke)
            return "Revoked"
        tokens = api.get_tokens()
    return [token for token in tokens if token.get("kind") == "personal"]


def _logout() -> str:
    """The stored token revokes itself, the file is removed; a token
    already invalid (401) is removed too"""
    _, password = auth.read_rc_file()
    if password is None:
        return "No credentials stored"
    if isinstance(password, auth.Token):
        _revoke_own_token(password)
    auth.remove_rc_file()
    return "Logged out"


def _revoke_own_token(token: str) -> None:
    """The token revokes itself; already invalid (401) is fine"""
    try:
        auth.Api(token=token).revoke_own_token()
    except HTTPError as err:
        if err.code != 401:
            raise RuntimeError(_error_message(err, {}))


def _ssh_keys_only(opts: argparse.Namespace) -> Any:
    """The ssh keys options with the stored credentials"""
    if not opts.add_key and not opts.list_keys:
        raise RuntimeError("the following arguments are required: -u/--user")
    if opts.list_keys:
        auth.ssh_keys()
    if opts.add_key:
        _add_ssh_key(opts.identity_file)
        return "Key added"
    return None


def _add_ssh_key(identity_file: str) -> None:
    """Add the key with the stored password, or with the password of the
    login of the stored token"""
    api = _password_api()
    if api is None:
        auth.add_ssh_key(identity_file)
        return
    with _http_errors({401: WRONG_PASSWORD}):
        auth.add_ssh_key(identity_file, api=api)


def _password_api() -> auth.Api | None:
    """With a stored token, the password of its login, asked: a token may
    not have the ssh-keys:add scope. None with a stored password."""
    login, secret = auth.read_stored_credentials()
    if not isinstance(secret, auth.Token):
        return None
    if not login:
        raise RuntimeError("the following arguments are required: -u/--user")
    return auth.Api(login, getpass.getpass())


def _message(result: str) -> str:
    """What a person sees of the result of a command"""
    return f"Credentials written to {auth.RC_FILE}" if result == "Written" else result


def auth_parse_and_run(opts: argparse.Namespace) -> Any:  # noqa: C901
    """Parse namespace 'opts' object and execute requested command
    :returns: result object
    """
    opts.view = views.tokens_list if opts.list_tokens else _message
    if opts.logout:
        return _logout()
    if opts.token_value is not None:
        return _store_token(_read_token(opts.token_value))
    if opts.list_tokens or opts.revoke:
        return _manage_tokens(opts)
    if opts.username is None:
        return _ssh_keys_only(opts)
    return _create_token(opts)


def main(args: list[str] | None = None) -> None:
    """Main command-line execution loop." """
    args = args or sys.argv[1:]
    parser = parse_options()
    common.main_cli(auth_parse_and_run, parser, args)
