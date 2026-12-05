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

"""Authentication file management"""

import binascii
import getpass
import json
import logging
import os
import os.path
import re
import sys
import time
from base64 import b64decode, b64encode, urlsafe_b64decode
from typing import Any

from requests.auth import AuthBase, HTTPBasicAuth

from iotlabcli.rest import Api, Token, TokenAuth

RC_FILE = os.getenv("IOTLAB_PASSWORD_FILE") or os.path.expanduser("~/.iotlabrc")
TOKEN_ENV = "IOTLAB_TOKEN"
EXPIRY_WARNING_DAYS = 30
# the expiry warning is shown once per process
_EXPIRY_WARNING: dict[str, bool] = {"shown": False}

_JWT = re.compile(r"[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")


def _b64url_json(part: str) -> Any:
    """JSON value of a base64url part of a JWT, None when it is not one"""
    try:
        raw = urlsafe_b64decode(part + "=" * (-len(part) % 4))
        return json.loads(raw.decode("utf-8"))
    except (binascii.Error, ValueError):
        return None


def is_token(value: str | None) -> bool:
    """A JWT: three base64url parts, the first a JSON header with an alg.
    A password with two dots is not one."""
    if not value or not _JWT.fullmatch(value):
        return False
    header = _b64url_json(value.split(".")[0])
    return isinstance(header, dict) and "alg" in header


def token_claims(token: str) -> dict:
    """Claims of a token, not verified (the API does), {} when unreadable"""
    parts = token.split(".")
    claims = _b64url_json(parts[1]) if len(parts) == 3 else None
    return claims if isinstance(claims, dict) else {}


def _warn_expiry(token: str) -> None:
    """Warn on stderr when the token expires within 30 days, once per
    process and only on a terminal (not in the logs of scripts); never
    shows the token"""
    exp = token_claims(token).get("exp")
    if not isinstance(exp, (int, float)) or _EXPIRY_WARNING["shown"]:
        return
    if not sys.stderr.isatty():
        return
    remaining = exp - time.time()
    if remaining > EXPIRY_WARNING_DAYS * 86400:
        return
    _EXPIRY_WARNING["shown"] = True
    day = time.strftime("%Y-%m-%d", time.gmtime(exp))
    state = "has expired" if remaining <= 0 else "expires on"
    print(
        f"Warning: your IoT-LAB token {state} {day}, "
        "run 'iotlab-auth -u <login>' to create a new one",
        file=sys.stderr,
    )


def get_user_credentials(
    username: str | None = None, password: str | None = None
) -> tuple[str | None, str | None]:
    """Return user credentials.
    If provided in arguments return them, if password missing, ask on console,
    else the IOTLAB_TOKEN environment variable, else the password file.
    A personal token is returned as the password, a rest.Token."""

    if (password is not None) and (username is not None):
        pass
    elif (password is None) and (username is not None):
        password = getpass.getpass()
    else:
        username, password = read_stored_credentials()
        if isinstance(password, Token):
            _warn_expiry(password)
    return username, password


def read_stored_credentials() -> tuple[str | None, str | None]:
    """Credentials of IOTLAB_TOKEN, else of the password file, without
    asking anything nor warning"""
    env_token = os.getenv(TOKEN_ENV)
    if env_token:
        if not is_token(env_token):
            raise ValueError(f"{TOKEN_ENV} is not an IoT-LAB token")
        sub = token_claims(env_token).get("sub")
        return (str(sub) if sub else None), Token(env_token)
    return read_rc_file()


def read_rc_file() -> tuple[str | None, str | None]:
    """Credentials of the rc file only: (login, password or Token)"""
    return _read_password_file()


def get_api_auth(username: str | None = None, password: str | None = None) -> AuthBase:
    """Authentication of the requests: Bearer for a personal token, Basic
    for a password (credentials as get_user_credentials)"""
    username, password = get_user_credentials(username, password)
    if isinstance(password, Token):
        return TokenAuth(password)
    return HTTPBasicAuth(username, password)


def auth_header(
    username: str | None = None, password: str | None = None
) -> dict[str, str]:
    """Authorization header of the credentials (as get_user_credentials:
    the given ones, else the stored ones), {} without any"""
    username, password = get_user_credentials(username, password)
    if password is None:
        return {}
    if isinstance(password, Token):
        return {"Authorization": f"Bearer {password}"}
    basic = b64encode(f"{username}:{password}".encode("utf-8")).decode("ascii")
    return {"Authorization": f"Basic {basic}"}


def check_user_credentials(username: str, password: str) -> bool:
    """Check that the given credentials are valid"""
    api = Api(username, password)
    return api.check_credential()


def _write_rc_file(line: str) -> None:
    """Write the rc file, owner only: the frontends are shared by many
    users. os.open sets the mode of a new file; an existing one keeps its
    mode, so restrict it before writing"""
    fd = os.open(RC_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.chmod(RC_FILE, 0o600)
    with os.fdopen(fd, "w") as rc_file:
        rc_file.write(line)


def write_password_file(username: str, password: str) -> None:
    """Create a password file for basic authentication http when
    command-line option username and password are used We write .iotlabrc
    file in user home directory with format username:base64(password)

    :param username: basic http auth username
    :type username: string
    :param password: basic http auth password
    :type password: string
    """
    assert (username is not None) and (password is not None)
    enc_password = b64encode(password.encode("utf-8")).decode("utf-8")
    _write_rc_file(f"{username}:{enc_password}")


def write_token_file(username: str, token: str) -> None:
    """Store a personal token in the rc file, in the password format
    login:base64(token): older iotlabcli versions sharing the file send it
    as a Basic password, which the API accepts"""
    if not username or not is_token(token):
        raise ValueError("Not an IoT-LAB token, nothing stored")
    write_password_file(username, token)


def remove_rc_file() -> bool:
    """Remove the rc file, False when there was none"""
    try:
        os.remove(RC_FILE)
    except FileNotFoundError:
        return False
    return True


def _parse_rc_line(line: str) -> tuple[str, str]:
    """(login, password or Token) of a line of the rc file; ValueError
    for another format"""
    username, enc_password = line.split(":")
    # a secret that is a JWT is a token, else a password
    password = b64decode(enc_password.encode("utf-8")).decode("utf-8")
    return username, Token(password) if is_token(password) else password


def _read_password_file() -> tuple[str | None, str | None]:
    """Try to read password file (.iotlabrc) in user home directory when
    command-line option username and password are not used. The line is
    login:base64(secret), the secret a password or a personal token
    """
    if not os.path.exists(RC_FILE):
        logging.info("Reading password file: no such file or directory: '%s'", RC_FILE)
        return None, None
    try:
        with open(RC_FILE, "r") as password_file:
            return _parse_rc_line(password_file.readline().strip())
    except (ValueError, binascii.Error):
        # never the content of the file in the message
        raise ValueError(f"Bad password file format: {RC_FILE!r}")


IDENTITY_FILE = os.path.expanduser("~/.ssh/id_rsa")


def add_ssh_key(identity_file: str | None = None, api: Api | None = None) -> None:
    """Install ssh key into user's iot-lab account"""

    if identity_file is None:
        identity_file = IDENTITY_FILE

    api = api or Api(*get_user_credentials())
    keys_json = api.get_ssh_keys()
    pub_key = identity_file + ".pub"
    with open(pub_key) as key_fh:
        key = key_fh.read().strip()

    keys = keys_json["sshkeys"]
    if key in keys:
        msg = f'Key is already configured:\n"{key}"'
        raise ValueError(msg)

    keys.append(key)

    api.set_ssh_keys(keys_json)


def ssh_keys(api: Api | None = None) -> None:
    """List ssh keys configured into user's iot-lab account"""

    api = api or Api(*get_user_credentials())
    keys_json = api.get_ssh_keys()

    print("SSH keys:")
    for key in keys_json["sshkeys"]:
        print(key)
