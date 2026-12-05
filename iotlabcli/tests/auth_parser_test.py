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

"""Test the iotlabcli.parser.auth module"""

import datetime
import io
import json
import os
import sys
import time
import unittest
from base64 import b64encode
from unittest.mock import Mock, patch

from requests.auth import HTTPBasicAuth

import iotlabcli.parser.auth as auth_parser
from iotlabcli import auth, rest
from iotlabcli.tests.auth_test import (
    RcFileTestCase,
    TtyStringIO,
    make_token,
    remove_file,
)
from iotlabcli.tests.my_mock import RequestRet

# pylint: disable=missing-docstring,too-many-public-methods

TEST_RC_FILE = "test_iotlabrc_parser_file"
DEFAULT_SCOPES = ["read", "experiments", "profiles", "firmwares", "streaming"]


def created(token, name="laptop"):
    """Answer of POST /auth/token"""
    return {
        "token": token,
        "jti": "jti1",
        "name": name,
        "scopes": DEFAULT_SCOPES,
        "expires": "2027-12-05T12:00:00+00:00",
    }


def ret(status, content="", headers=None):
    """A response: content JSON encoded, or a str body as is"""
    if not isinstance(content, str):
        content = json.dumps(content)
    return RequestRet(status, content=content, headers=headers)


def rc_line(login, secret):
    """Line of the rc file: login:base64(secret)"""
    return f"{login}:{b64encode(secret.encode('utf-8')).decode('utf-8')}"


PERSONAL = {"jti": "jti1", "name": "laptop", "kind": "personal", "scopes": ["read"]}
# the portal session of the user, in the answers of GET /user/tokens
SESSION = {"jti": "jti2", "name": "portal", "kind": "session", "scopes": []}

HTML_ERROR = "<html><body><h1>HTTP Status 500</h1>Internal error</body></html>"
FUTURE_DAY = (datetime.date.today() + datetime.timedelta(days=60)).isoformat()


class TestAuthTokens(RcFileTestCase):
    """iotlab-auth options of the personal tokens, requests mocked"""

    rc_file = TEST_RC_FILE

    def setUp(self):
        super().setUp()
        self.stdout = patch("sys.stdout", new_callable=io.StringIO).start()
        self.stderr = patch("sys.stderr", new_callable=io.StringIO).start()
        self.getpass = patch("getpass.getpass", return_value="prompted").start()
        patch("iotlabcli.parser.auth.default_token_name", return_value="laptop").start()
        self.request = patch("requests.request").start()
        self.token = make_token(sub="user", exp=int(time.time()) + 300 * 86400)

    def answer(self, status, content="", headers=None):
        self.request.side_effect = None
        self.request.return_value = ret(status, content, headers)

    def answers(self, *rets):
        """Answers of successive requests"""
        self.request.side_effect = list(rets)

    def call(self):
        """method, url, kwargs of the last request"""
        args, kwargs = self.request.call_args
        return args[0], args[1], kwargs

    def rc_content(self):
        with open(TEST_RC_FILE, encoding="utf-8") as rc_file:
            return rc_file.read()

    def output(self):
        out = self.stdout.getvalue() + self.stderr.getvalue()
        self.assertNotIn(self.token, out)
        return out

    def test_create_token(self):
        """-u/-p: a token created with the password, stored, never the
        password"""
        self.answer(200, created(self.token))
        auth_parser.main(["-u", "user", "-p", "pwd"])
        method, url, kwargs = self.call()
        self.assertEqual(("post", rest.Api.url + "auth/token"), (method, url))
        self.assertEqual(HTTPBasicAuth("user", "pwd"), kwargs["auth"])
        self.assertEqual(
            {"name": "laptop", "scopes": DEFAULT_SCOPES, "expires": "1y"},
            kwargs["json"],
        )
        self.assertEqual(rc_line("user", self.token), self.rc_content())
        self.assertNotIn("pwd", self.rc_content())
        self.assertIn("Written", self.output())
        self.assertFalse(self.getpass.called)

    def test_create_token_options(self):
        """--name, --scopes, --expires; the password asked; the login of
        the token stored (an email given)"""
        self.answer(200, created(self.token, "ci"))
        auth_parser.main(
            [
                "-u",
                "user@example.org",
                "--name",
                "ci",
                "--scopes",
                "read, experiments",
                "--expires",
                FUTURE_DAY,
            ]
        )
        _, _, kwargs = self.call()
        self.assertEqual(HTTPBasicAuth("user@example.org", "prompted"), kwargs["auth"])
        self.assertEqual(
            {"name": "ci", "scopes": ["read", "experiments"], "expires": FUTURE_DAY},
            kwargs["json"],
        )
        self.assertEqual(rc_line("user", self.token), self.rc_content())

    def test_create_token_bad_expires(self):
        """--expires checked before any request: a value, a date, a past
        date"""
        yesterday = (datetime.date.today() - datetime.timedelta(days=2)).isoformat()
        for value in ("2w", "2027-02-30", "2027-1-31", yesterday):
            with self.assertRaises(SystemExit):
                auth_parser.main(["-u", "user", "-p", "pwd", "--expires", value])
        self.assertFalse(self.request.called)
        self.assertIn("the date is past", self.output())

    def test_create_token_no_scope(self):
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd", "--scopes", " , "])
        self.assertFalse(self.request.called)

    def test_create_token_wrong_password(self):
        self.answer(401, {"detail": "Invalid credentials"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertIn("Wrong login:password", self.output())
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_create_token_rate_limited(self):
        self.answer(429, {"detail": "Too many logins"}, headers={"Retry-After": "42"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertIn("retry in 42 seconds", self.output())
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_create_token_fallback(self):
        """No tokens on this API (404, 405, 503, a 5xx not JSON as the
        Java 1.0 API): the password checked with GET /user and stored as
        before, one line said"""
        cases = (
            ret(404, {"detail": "Not Found"}),
            ret(405, {"detail": "Method Not Allowed"}),
            ret(503, {"detail": "tokens disabled"}),
            ret(500, HTML_ERROR),
            ret(502, ""),
        )
        for error in cases:
            remove_file(TEST_RC_FILE)
            self.stderr.seek(0)
            self.stderr.truncate()
            self.answers(error, ret(200, {"login": "user"}))
            auth_parser.main(["-u", "user", "-p", "pwd"])
            method, url, kwargs = self.call()
            self.assertEqual(("get", rest.Api.url + "user"), (method, url))
            self.assertEqual(HTTPBasicAuth("user", "pwd"), kwargs["auth"])
            self.assertEqual(rc_line("user", "pwd"), self.rc_content())
            self.assertEqual(
                "tokens are not available on this API, password stored\n",
                self.stderr.getvalue(),
            )
            self.assertNotIn("<html", self.output())

    def test_create_token_fallback_wrong_password(self):
        """The fallback checks the password: nothing stored when wrong"""
        self.answers(ret(500, HTML_ERROR), ret(401, HTML_ERROR))
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertIn("Wrong login:password", self.output())
        self.assertNotIn("<html", self.output())
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_create_token_json_server_error(self):
        """A JSON 5xx is reported, formatted, nothing stored"""
        self.answer(500, {"detail": "Tokens store unavailable"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertIn("HTTP Error 500: Tokens store unavailable", self.output())
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_create_token_refused_scope(self):
        """422 reported with the messages of its detail"""
        self.answer(422, {"detail": "Scopes refused in a personal token: tokens"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd", "--scopes", "tokens"])
        self.assertIn(
            "HTTP Error 422: Scopes refused in a personal token: tokens", self.output()
        )
        detail = [{"loc": ["body", "name"], "msg": "String should have at most"}]
        self.answer(422, {"detail": detail})
        with self.assertRaises(SystemExit):
            auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertIn("HTTP Error 422: String should have at most", self.output())
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_store_token(self):
        """--token: checked with GET /user, stored with its login"""
        self.answer(200, {"login": "user"})
        auth_parser.main(["--token", self.token])
        method, url, kwargs = self.call()
        self.assertEqual(("get", rest.Api.url + "user"), (method, url))
        self.assertEqual(rest.TokenAuth(self.token), kwargs["auth"])
        self.assertEqual(rc_line("user", self.token), self.rc_content())
        self.assertIn("Written", self.output())

    def test_store_token_prompt(self):
        """--token without a value: asked without echo"""
        self.getpass.return_value = self.token
        self.answer(200, {"login": "user"})
        auth_parser.main(["--token"])
        self.assertTrue(self.getpass.called)
        self.assertEqual(rc_line("user", self.token), self.rc_content())

    def test_store_token_stdin(self):
        """--token -: one line read from stdin"""
        patch("sys.stdin", io.StringIO(self.token + "\nnext\n")).start()
        self.answer(200, {"login": "user"})
        auth_parser.main(["--token", "-"])
        _, _, kwargs = self.call()
        self.assertEqual(rest.TokenAuth(self.token), kwargs["auth"])
        self.assertEqual(rc_line("user", self.token), self.rc_content())
        self.assertFalse(self.getpass.called)

    def test_store_not_a_token(self):
        """--token with a value that is not a token: no request"""
        with self.assertRaises(SystemExit):
            auth_parser.main(["--token", "password"])
        self.assertIn("not an IoT-LAB token", self.output())
        self.assertFalse(self.request.called)

    def test_store_invalid_token(self):
        self.answer(401, {"detail": "Invalid token"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["--token", self.token])
        self.assertIn("Invalid token", self.output())
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_list_tokens(self):
        """--list-tokens: the password asked, the login of the stored token"""
        auth.write_token_file("user", self.token)
        self.answer(200, [PERSONAL, SESSION])
        auth_parser.main(["--list-tokens"])
        method, url, kwargs = self.call()
        self.assertEqual(("get", rest.Api.url + "user/tokens"), (method, url))
        self.assertEqual(HTTPBasicAuth("user", "prompted"), kwargs["auth"])
        # the personal tokens only, not the sessions of the portal
        self.assertEqual([PERSONAL], json.loads(self.output()))

    def test_list_tokens_user(self):
        """--list-tokens with -u/-p, no stored file"""
        self.answer(200, [SESSION])
        auth_parser.main(["--list-tokens", "-u", "other", "-p", "pwd"])
        _, _, kwargs = self.call()
        self.assertEqual(HTTPBasicAuth("other", "pwd"), kwargs["auth"])
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_create_token_revokes_the_replaced_token(self):
        """-u: the token of the rc file revokes itself once the new one is
        stored; an invalid one (401) is fine, another error only warned"""
        old = make_token(sub="user", jti="old")
        for answer in (ret(204), ret(401, {"detail": "Invalid token"})):
            auth.write_token_file("user", old)
            self.answers(ret(200, created(self.token)), answer)
            auth_parser.main(["-u", "user", "-p", "pwd"])
            method, url, kwargs = self.call()
            self.assertEqual(("delete", rest.Api.url + "auth/token"), (method, url))
            self.assertEqual(rest.TokenAuth(old), kwargs["auth"])
            self.assertEqual(rc_line("user", self.token), self.rc_content())
        auth.write_token_file("user", old)
        self.answers(ret(200, created(self.token)), ret(500, {"detail": "error"}))
        auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertEqual(rc_line("user", self.token), self.rc_content())
        self.assertIn("previous token is not revoked: HTTP Error 500", self.output())

    def test_create_token_over_a_password(self):
        """A password in the rc file: nothing to revoke"""
        auth.write_password_file("user", "pwd")
        self.answer(200, created(self.token))
        auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertEqual(1, self.request.call_count)
        self.assertEqual(rc_line("user", self.token), self.rc_content())

    def test_create_token_over_a_bad_file(self):
        """An rc file of another format: replaced, nothing to revoke"""
        with open(TEST_RC_FILE, "w", encoding="utf-8") as rc_file:
            rc_file.write("not:a:line\n")
        self.answer(200, created(self.token))
        auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertEqual(1, self.request.call_count)
        self.assertEqual(rc_line("user", self.token), self.rc_content())

    def test_add_ssh_key_token_without_login(self):
        """IOTLAB_TOKEN without a sub: no login to ask the password of"""
        os.environ["IOTLAB_TOKEN"] = make_token(sub="")
        with self.assertRaises(SystemExit):
            auth_parser.main(["-k"])
        self.assertIn("-u/--user", self.output())
        self.assertFalse(self.getpass.called)
        self.assertFalse(self.request.called)

    def test_store_token_revokes_the_replaced_token(self):
        old = make_token(sub="user", jti="old")
        auth.write_token_file("user", old)
        self.answers(ret(200, {"login": "user"}), ret(204))
        auth_parser.main(["--token", self.token])
        method, url, kwargs = self.call()
        self.assertEqual(("delete", rest.Api.url + "auth/token"), (method, url))
        self.assertEqual(rest.TokenAuth(old), kwargs["auth"])
        self.assertEqual(rc_line("user", self.token), self.rc_content())
        # the same token stored again: never revoked
        self.answers(ret(200, {"login": "user"}))
        auth_parser.main(["--token", self.token])
        method, _, _ = self.call()
        self.assertEqual("get", method)
        self.assertEqual(rc_line("user", self.token), self.rc_content())

    def test_store_token_without_read_scope(self):
        """--token: a 403 on GET /user is a valid token without the read
        scope, stored with its sub"""
        token = make_token(sub="ci-user")
        self.answer(403, {"detail": "Token scope required: read"})
        auth_parser.main(["--token", token])
        self.assertEqual(rc_line("ci-user", token), self.rc_content())

    def test_add_ssh_key_after_token(self):
        """The documented sequence: -u stores a token, then -k asks the
        password of its login and adds the key with it"""
        identity = TEST_RC_FILE + "_id"
        with open(identity + ".pub", "w", encoding="utf-8") as pub:
            pub.write("ssh-ed25519 AAAA user@laptop\n")
        self.addCleanup(remove_file, identity + ".pub")
        self.answer(200, created(self.token))
        auth_parser.main(["-u", "user", "-p", "pwd"])
        self.assertFalse(self.getpass.called)
        self.answers(ret(200, {"sshkeys": []}), ret(200))
        auth_parser.main(["-k", "-i", identity])
        self.assertTrue(self.getpass.called)
        method, url, kwargs = self.call()
        self.assertEqual(("post", rest.Api.url + "user/keys"), (method, url))
        self.assertEqual(HTTPBasicAuth("user", "prompted"), kwargs["auth"])
        self.assertEqual({"sshkeys": ["ssh-ed25519 AAAA user@laptop"]}, kwargs["json"])
        self.assertIn("Key added", self.output())
        self.assertEqual(rc_line("user", self.token), self.rc_content())

    def test_add_ssh_key_after_token_wrong_password(self):
        auth.write_token_file("user", self.token)
        self.answer(401, {"detail": "Invalid credentials"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["-k"])
        self.assertIn("Wrong login:password", self.output())

    def test_list_tokens_no_login(self):
        with self.assertRaises(SystemExit):
            auth_parser.main(["--list-tokens"])
        self.assertIn("-u/--user", self.output())
        self.assertFalse(self.request.called)

    def test_revoke(self):
        auth.write_token_file("user", self.token)
        self.answer(204)
        auth_parser.main(["--revoke", "jti1"])
        method, url, kwargs = self.call()
        self.assertEqual(("delete", rest.Api.url + "user/tokens/jti1"), (method, url))
        self.assertEqual(HTTPBasicAuth("user", "prompted"), kwargs["auth"])
        self.assertIn("Revoked", self.output())
        self.assertTrue(os.path.exists(TEST_RC_FILE))

    def test_logout(self):
        """--logout: the stored token revokes itself, the file removed"""
        auth.write_token_file("user", self.token)
        self.answer(204)
        auth_parser.main(["--logout"])
        method, url, kwargs = self.call()
        self.assertEqual(("delete", rest.Api.url + "auth/token"), (method, url))
        self.assertEqual(rest.TokenAuth(self.token), kwargs["auth"])
        self.assertFalse(os.path.exists(TEST_RC_FILE))
        self.assertIn("Logged out", self.output())

    def test_logout_invalid_token(self):
        """A token already revoked or expired: the file removed anyway"""
        auth.write_token_file("user", self.token)
        self.answer(401, {"detail": "Invalid token"})
        auth_parser.main(["--logout"])
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_logout_server_error(self):
        """The token not revoked: the file kept"""
        auth.write_token_file("user", self.token)
        self.answer(500, {"detail": "error"})
        with self.assertRaises(SystemExit):
            auth_parser.main(["--logout"])
        self.assertIn("HTTP Error 500: error", self.output())
        self.assertTrue(os.path.exists(TEST_RC_FILE))

    def test_logout_old_file(self):
        """An old password file: removed, no request"""
        auth.write_password_file("user", "pwd")
        auth_parser.main(["--logout"])
        self.assertFalse(self.request.called)
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_logout_nothing_stored(self):
        auth_parser.main(["--logout"])
        self.assertFalse(self.request.called)
        self.assertIn("No credentials stored", self.output())

    def test_expiry_warning_on_list(self):
        """The 30 days warning when the stored token is read"""
        self.stderr = patch("sys.stderr", new_callable=TtyStringIO).start()
        auth.write_token_file("user", make_token(sub="user", exp=int(time.time())))
        self.answer(200, [SESSION])
        auth_parser.main(["--list-tokens"])
        self.assertIn("expire", self.stderr.getvalue())


class TestDefaultTokenName(unittest.TestCase):
    @patch("socket.getfqdn", return_value="grenoble.iot-lab.info")
    @patch("socket.gethostname", return_value="grenoble")
    def test_frontend(self, _hostname, _fqdn):
        self.assertEqual("frontend grenoble", auth_parser.default_token_name())

    @patch("socket.getfqdn", return_value="laptop.home")
    @patch("socket.gethostname", return_value="laptop.home")
    def test_laptop(self, _hostname, _fqdn):
        self.assertEqual("laptop", auth_parser.default_token_name())

    @patch("socket.getfqdn", return_value="localhost")
    @patch("socket.gethostname", return_value="")
    def test_no_hostname(self, _hostname, _fqdn):
        self.assertEqual("iotlabcli", auth_parser.default_token_name())


@patch("sys.stderr", sys.stdout)
@patch("iotlabcli.auth.RC_FILE", "test_iotlabrc_main_parser_file")
@patch.dict(os.environ, {"IOTLAB_TOKEN": ""})
@patch("iotlabcli.auth.ssh_keys")
@patch("iotlabcli.auth.add_ssh_key")
@patch("iotlabcli.auth.write_token_file")
@patch("iotlabcli.parser.auth.default_token_name", Mock(return_value="laptop"))
@patch("requests.request", Mock(side_effect=AssertionError("network")))
class TestMainAuthParser(unittest.TestCase):
    @patch("getpass.getpass")
    def test_main(self, getpass_m, store_m, ssh_key_m, ssh_keys_m):
        """Test parser.auth.main function"""
        getpass_m.return_value = "password2"
        token = make_token(sub="super_user")

        with patch("iotlabcli.auth.Api") as api_class:
            api = api_class.return_value
            api.create_token.return_value = created(token)

            auth_parser.main(["-u", "super_user", "-p", "password"])
            api_class.assert_called_with("super_user", "password")
            store_m.assert_called_with("super_user", token)
            self.assertFalse(getpass_m.called)

            # nothing asked
            self.assertRaises(SystemExit, auth_parser.main, ["-p", "test"])

            # SSH key file
            auth_parser.main(["--add-ssh-key"])
            ssh_key_m.assert_called_with(auth.IDENTITY_FILE)

            auth_parser.main(["--add-ssh-key", "--identity-file", "test"])
            ssh_key_m.assert_called_with("test")

            # Add ssh key with -u/-p options but key is already set: the
            # password used, the token may not have the ssh-keys:add scope
            ssh_key_m.reset_mock()
            ssh_key_m.side_effect = ValueError("key message")
            auth_parser.main(["-u", "super_user", "-p", "password", "--add-ssh-key"])
            store_m.assert_called_with("super_user", token)
            ssh_key_m.assert_called_with(auth.IDENTITY_FILE, api=api)

            # List SSH keys
            auth_parser.main(["--list-ssh-key"])
            ssh_keys_m.assert_called_once()

            # List ssh key with -u/-p options
            ssh_keys_m.reset_mock()
            auth_parser.main(["-u", "super_user", "-p", "password", "--list-ssh-keys"])
            ssh_keys_m.assert_called_once_with(api=api)

    def test_main_exceptions(self, store_m, ssh_key_m, ssh_keys_m):
        """Test parser.auth.main error cases"""
        # pylint:disable=unused-argument
        with patch("iotlabcli.auth.Api") as api_class:
            api = api_class.return_value
            api.create_token.return_value = created(make_token())

            store_m.side_effect = IOError("message")
            self.assertRaises(
                SystemExit, auth_parser.main, ["-u", "error", "-p", "password"]
            )

            store_m.side_effect = KeyboardInterrupt()
            self.assertRaises(
                SystemExit, auth_parser.main, ["-u", "ctrl_c", "-p", "password"]
            )

            ssh_key_m.side_effect = ValueError("message")
            self.assertRaises(SystemExit, auth_parser.main, ["--add-ssh-key"])
