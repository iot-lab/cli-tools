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

"""Test the iotlabcli.auth module"""

# pylint:disable=too-many-public-methods

import io
import json
import os
import stat
import time
import unittest
from base64 import b64encode, urlsafe_b64encode
from unittest.mock import mock_open, patch

from requests.auth import HTTPBasicAuth

from iotlabcli import auth, rest

TEST_RC_FILE = "test_iotlabrc_file"


def remove_file(path):
    """Remove a test file, if any"""
    try:
        os.remove(path)
    except OSError:
        pass


class RcFileTestCase(unittest.TestCase):
    """A test rc file, removed before and after, IOTLAB_TOKEN unset"""

    rc_file = TEST_RC_FILE

    def setUp(self):
        remove_file(self.rc_file)
        patch("iotlabcli.auth.RC_FILE", self.rc_file).start()
        patch.dict(os.environ).start()
        os.environ.pop("IOTLAB_TOKEN", None)
        patch.dict("iotlabcli.auth._EXPIRY_WARNING", {"shown": False}).start()
        # no test reaches the network
        patch("requests.request", side_effect=AssertionError("network")).start()

    def tearDown(self):
        remove_file(self.rc_file)
        patch.stopall()


class TestAuthModule(RcFileTestCase):
    """Test the experiment.auth module"""

    def setUp(self):
        super().setUp()
        self.passwords = []
        m_getpass = patch("getpass.getpass").start()
        m_getpass.side_effect = self.getpass

    def getpass(self):
        """Getpass mock"""
        return self.passwords.pop()

    def test_write_then_read(self):
        """Test writing auth then reading it back"""
        # pylint: disable=protected-access
        auth.write_password_file("username", "password")
        self.assertEqual(("username", "password"), auth.get_user_credentials())

    def test_password_file_owner_only(self):
        """The password file is readable by its owner only, whatever the
        umask (a frontend is shared by many users)"""
        umask = os.umask(0o022)
        try:
            auth.write_password_file("username", "password")
        finally:
            os.umask(umask)
        self.assertEqual(0o600, stat.S_IMODE(os.stat(TEST_RC_FILE).st_mode))

    def test_existing_password_file_restricted(self):
        """An existing password file readable by others is restricted when
        it is rewritten, and its old content replaced"""
        with open(TEST_RC_FILE, "w", encoding="utf-8") as rc_file:
            rc_file.write("someone:" + "x" * 64)
        os.chmod(TEST_RC_FILE, 0o644)
        auth.write_password_file("username", "password")
        self.assertEqual(0o600, stat.S_IMODE(os.stat(TEST_RC_FILE).st_mode))
        self.assertEqual(("username", "password"), auth.get_user_credentials())

    def test_read_with_no_file(self):
        """Test reading password with no file"""
        # pylint: disable=protected-access
        self.assertEqual((None, None), auth._read_password_file())

    @patch("iotlabcli.auth._read_password_file")
    def test_get_user_credentials(self, m_read):
        """Test auth.get_user_credentials"""
        m_read.return_value = ("super_user", "super_passwd")
        # passwords given
        self.assertEqual(
            ("user", "passwd"), auth.get_user_credentials("user", "passwd")
        )
        self.passwords = ["password_prompt"]
        self.assertEqual(("user", "password_prompt"), auth.get_user_credentials("user"))

        self.assertEqual(("super_user", "super_passwd"), auth.get_user_credentials())

    def test_error__read_password_file(self):
        """Test Error while reading password file"""
        # pylint: disable=protected-access
        open_name = "iotlabcli.auth.open"
        m_open = mock_open(read_data="invalid_format:paswd:third_field")
        open(TEST_RC_FILE, "wb").close()  # pylint:disable=consider-using-with
        with patch(open_name, m_open, create=True):
            self.assertRaises(ValueError, auth._read_password_file)

    @patch("iotlabcli.auth.Api")
    def test_check_user_credentials(self, m_api_class):
        """Check the check_user_credentials function"""
        api = m_api_class.return_value
        api.check_credential.return_value = True
        self.assertEqual(True, auth.check_user_credentials("user", "password"))


TEST_SSH_IDENTITY_FILE = "test_ssh_key_file"
TEST_SSH_PUB_FILE = TEST_SSH_IDENTITY_FILE + ".pub"
TEST_SSHKEYS = {"sshkeys": ["test"]}
TEST_KEY = "testkey"


class TestSSHKeyFeature(unittest.TestCase):
    """Test the ssh key feature from auth module"""

    def setUp(self):
        try:
            os.remove(TEST_SSH_PUB_FILE + ".pub")
        except OSError:
            pass
        with open(TEST_SSH_PUB_FILE, "w") as key_file:
            key_file.write(TEST_KEY)
        patch("iotlabcli.auth.IDENTITY_FILE", TEST_SSH_IDENTITY_FILE).start()

    def tearDown(self):
        os.remove(TEST_SSH_PUB_FILE)
        patch.stopall()

    @patch("iotlabcli.auth.Api")
    def test_add_ssh_key(self, m_api_class):
        """Check the add_ssh_key function"""

        api = m_api_class.return_value
        api.get_ssh_keys.return_value = TEST_SSHKEYS

        auth.add_ssh_key()
        api.get_ssh_keys.assert_called_once()
        test_keys = TEST_SSHKEYS
        test_keys["sshkeys"].append(TEST_SSHKEYS)
        api.set_ssh_keys.assert_called_with(test_keys)

        api.get_ssh_keys.reset_mock()
        # Cannot add a key that is already stored (here it's in test_keys)
        self.assertRaises(ValueError, auth.add_ssh_key, TEST_SSH_IDENTITY_FILE)
        api.get_ssh_keys.assert_called_once()

    @patch("iotlabcli.auth.Api")
    def test_ssh_keys(self, m_api_class):  # pylint:disable=no-self-use
        """Check the ssh_keys function"""
        api = m_api_class.return_value
        api.get_ssh_keys.return_value = TEST_SSHKEYS
        auth.ssh_keys()
        api.get_ssh_keys.assert_called_once()


def make_token(sub="username", exp=None, jti="jti1"):
    """A token shaped like the ones of the API (the signature is not
    checked by the client)"""

    def b64(data):
        raw = json.dumps(data).encode("utf-8")
        return urlsafe_b64encode(raw).decode("utf-8").rstrip("=")

    claims = {"sub": sub, "jti": jti, "iat": 0}
    if exp is not None:
        claims["exp"] = exp
    return ".".join((b64({"alg": "EdDSA", "typ": "JWT"}), b64(claims), "c2lnbmF0dXJl"))


class TtyStringIO(io.StringIO):
    """A stderr that is a terminal"""

    def isatty(self):
        return True


class TestTokenFile(RcFileTestCase):
    """Personal tokens stored in the rc file or given by IOTLAB_TOKEN"""

    def setUp(self):
        super().setUp()
        self.stderr = patch("sys.stderr", new_callable=TtyStringIO).start()
        self.token = make_token(exp=int(time.time()) + 300 * 86400)

    def test_write_token_file_format_and_mode(self):
        """The password format login:base64(token), owner only: older
        iotlabcli versions sharing the file send it as a Basic password"""
        umask = os.umask(0o022)
        try:
            auth.write_token_file("username", self.token)
        finally:
            os.umask(umask)
        with open(TEST_RC_FILE, encoding="utf-8") as rc_file:
            line = rc_file.read()
        enc_token = b64encode(self.token.encode("utf-8")).decode("utf-8")
        self.assertEqual(f"username:{enc_token}", line)
        self.assertEqual(0o600, stat.S_IMODE(os.stat(TEST_RC_FILE).st_mode))

    def test_read_token_file(self):
        """The token comes back as the password, typed as a token"""
        auth.write_token_file("username", self.token)
        username, password = auth.get_user_credentials()
        self.assertEqual(("username", self.token), (username, password))
        self.assertIsInstance(password, rest.Token)
        self.assertEqual("", self.stderr.getvalue())

    def test_read_old_file(self):
        """The old login:base64(password) is still read, as a password"""
        auth.write_password_file("username", "pass.with.dots")
        username, password = auth.get_user_credentials()
        self.assertEqual(("username", "pass.with.dots"), (username, password))
        self.assertNotIsInstance(password, rest.Token)

    def test_read_old_file_holding_a_token(self):
        """A JWT stored as an old format password is a token"""
        auth.write_password_file("username", self.token)
        _, password = auth.get_user_credentials()
        self.assertIsInstance(password, rest.Token)

    def test_iotlab_token_env_wins(self):
        """IOTLAB_TOKEN overrides the rc file, its login from the token"""
        auth.write_password_file("other", "password")
        env_token = make_token(sub="envuser")
        os.environ["IOTLAB_TOKEN"] = env_token
        username, password = auth.get_user_credentials()
        self.assertEqual(("envuser", env_token), (username, password))
        self.assertIsInstance(password, rest.Token)

    def test_username_given_ignores_token(self):
        """-u/-p win over the stored token and IOTLAB_TOKEN"""
        os.environ["IOTLAB_TOKEN"] = self.token
        self.assertEqual(("user", "pwd"), auth.get_user_credentials("user", "pwd"))

    def test_expiry_warning(self):
        """A warning on stderr when the token expires within 30 days,
        without the token"""
        soon = make_token(exp=int(time.time()) + 10 * 86400)
        auth.write_token_file("username", soon)
        auth.get_user_credentials()
        warning = self.stderr.getvalue()
        self.assertIn("expires on", warning)
        self.assertIn("iotlab-auth", warning)
        self.assertNotIn(soon, warning)

    def test_expiry_warning_once(self):
        """The warning is shown once per process"""
        auth.write_token_file("username", make_token(exp=int(time.time()) + 86400))
        auth.get_user_credentials()
        auth.get_user_credentials()
        self.assertEqual(1, self.stderr.getvalue().count("Warning"))

    def test_expiry_warning_tty_only(self):
        """No warning when stderr is not a terminal (scripts)"""
        stderr = patch("sys.stderr", new_callable=io.StringIO).start()
        auth.write_token_file("username", make_token(exp=int(time.time()) + 86400))
        auth.get_user_credentials()
        self.assertEqual("", stderr.getvalue())

    def test_iotlab_token_env_invalid(self):
        """IOTLAB_TOKEN that is not a token: a clear error, not shown"""
        os.environ["IOTLAB_TOKEN"] = "my-password"
        with self.assertRaises(ValueError) as err:
            auth.get_user_credentials()
        self.assertIn("IOTLAB_TOKEN is not an IoT-LAB token", str(err.exception))
        self.assertNotIn("my-password", str(err.exception))

    def test_write_not_a_token(self):
        """write_token_file refuses a value that is not a token"""
        with self.assertRaises(ValueError):
            auth.write_token_file("username", "password")
        with self.assertRaises(ValueError):
            auth.write_token_file("", self.token)
        self.assertFalse(os.path.exists(TEST_RC_FILE))

    def test_token_repr_hidden(self):
        """The repr of a Token never shows it"""
        self.assertNotIn(self.token, repr(rest.Token(self.token)))
        self.assertNotIn(self.token, repr((rest.Token(self.token),)))

    def test_expired_warning(self):
        """An expired token says so"""
        auth.write_token_file("username", make_token(exp=int(time.time()) - 10))
        auth.get_user_credentials()
        self.assertIn("expired", self.stderr.getvalue())

    def test_no_warning_without_exp(self):
        """A token that never expires gives no warning"""
        auth.write_token_file("username", make_token())
        auth.get_user_credentials()
        self.assertEqual("", self.stderr.getvalue())

    def test_get_api_auth(self):
        """Bearer for a token, Basic for a password"""
        auth.write_token_file("username", self.token)
        api_auth = auth.get_api_auth()
        self.assertIsInstance(api_auth, rest.TokenAuth)
        self.assertEqual({"Authorization": f"Bearer {self.token}"}, auth.auth_header())

        api_auth = auth.get_api_auth("user", "pwd")
        self.assertIsInstance(api_auth, HTTPBasicAuth)
        self.assertEqual(("user", "pwd"), (api_auth.username, api_auth.password))

    def test_auth_header_basic_and_none(self):
        """Basic header for an old file, nothing without credentials"""
        self.assertEqual({}, auth.auth_header())
        auth.write_password_file("user", "pwd")
        basic = b64encode(b"user:pwd").decode("ascii")
        self.assertEqual({"Authorization": f"Basic {basic}"}, auth.auth_header())

    def test_auth_header_given_credentials(self):
        """-u/-p of the command apply over the stored token; a login alone
        asks its password"""
        auth.write_token_file("username", self.token)
        basic = b64encode(b"user:pwd").decode("ascii")
        self.assertEqual(
            {"Authorization": f"Basic {basic}"}, auth.auth_header("user", "pwd")
        )
        basic = b64encode(b"user:asked").decode("ascii")
        with patch("getpass.getpass", return_value="asked"):
            header = auth.auth_header("user")
        self.assertEqual({"Authorization": f"Basic {basic}"}, header)
        self.assertEqual({"Authorization": f"Bearer {self.token}"}, auth.auth_header())

    def test_bad_token_file(self):
        """A line of three fields is a format error that does not show the
        line"""
        with open(TEST_RC_FILE, "w", encoding="utf-8") as rc_file:
            rc_file.write("token:username:not-a-token\n")
        with self.assertRaises(ValueError) as err:
            auth.get_user_credentials()
        self.assertIn("Bad password file format", str(err.exception))

    def test_remove_rc_file(self):
        """remove_rc_file removes the file, no error when it is missing"""
        auth.write_token_file("username", self.token)
        auth.remove_rc_file()
        self.assertFalse(os.path.exists(TEST_RC_FILE))
        auth.remove_rc_file()

    def test_is_token(self):
        """Three base64url parts, a JSON header with an alg"""
        self.assertTrue(auth.is_token(self.token))
        self.assertFalse(auth.is_token("pass.with.dots"))
        self.assertFalse(auth.is_token("a.b"))
        self.assertFalse(auth.is_token("e30.e30.e30"))

    def test_token_claims(self):
        """Claims of the token payload, empty when it is not decodable"""
        self.assertEqual("username", auth.token_claims(self.token)["sub"])
        self.assertEqual({}, auth.token_claims("a.%%%.c"))
