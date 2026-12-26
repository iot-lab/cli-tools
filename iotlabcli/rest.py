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

"""Rest API class

Methods are meant to be used internally.

Users will only instanciate an Api object and pass it as
first parameter to the function.

"""

import sys
from typing import Any

import requests
from requests.auth import AuthBase, HTTPBasicAuth

from iotlabcli import helpers

# pylint: disable=import-error,no-name-in-module
# pylint: disable=wrong-import-order
try:  # pragma: no cover
    from urllib.error import HTTPError
    from urllib.parse import quote, urlencode, urljoin
except ImportError:  # pragma: no cover
    # pylint: disable=import-error,no-name-in-module,ungrouped-imports
    from urllib import urlencode

    from urllib2 import HTTPError
    from urlparse import urljoin


try:  # pragma: no cover
    # With newer versions of requests, old python version may
    # raise an InsecurePlatformWarning
    #   https://urllib3.readthedocs.org/en/latest/\
    #       security.html#insecureplatformwarning

    # It can be fixed by installing pyopenssl support as described here
    #   https://urllib3.readthedocs.org/en/latest/\
    #       security.html#openssl-pyopenssl
    #
    # Dependencies can be installed with
    #     pip install iotlabcli[secure]

    import urllib3.contrib.pyopenssl

    urllib3.contrib.pyopenssl.inject_into_urllib3()
except ImportError:
    pass


class Token(str):
    """A personal token used where a password is expected: the
    credentials read from the rc file or IOTLAB_TOKEN are (login, Token),
    and Api sends a Token in a Bearer header"""

    __slots__ = ()

    def __repr__(self) -> str:
        return "Token(<hidden>)"


class TokenAuth(AuthBase):
    """Bearer authentication with a personal token; its repr never
    shows the token"""

    def __init__(self, token: str) -> None:
        self.token = token

    def __call__(self, request: Any) -> Any:
        request.headers["Authorization"] = f"Bearer {self.token}"
        return request

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TokenAuth) and self.token == other.token

    def __ne__(self, other: object) -> bool:
        return not self == other

    def __hash__(self) -> int:
        return hash(self.token)

    def __repr__(self) -> str:
        return "TokenAuth(<hidden>)"


# pylint: disable=maybe-no-member,no-member
class Api:  # pylint:disable=too-many-public-methods
    """IoT-Lab REST API"""

    _cache = {}
    url = helpers.read_custom_api_url() or "https://www.iot-lab.info/api/"
    # seconds before a request without answer is an error, None: never
    timeout: float | None = None

    def __init__(
        self,
        username: str | None = None,
        password: str | None = None,
        token: str | None = None,
    ) -> None:
        """
        :param username: username for Basic password auth
        :param password: password for Basic auth, or a Token
        :param token: personal token, sent in a Bearer header
        """
        if token is None and isinstance(password, Token):
            token = password
        self.auth: AuthBase
        if token is not None:
            self.auth = TokenAuth(token)
        else:
            self.auth = HTTPBasicAuth(username, password)

    def get_sites_details(self) -> Any:
        """Get testbed sites details"""
        return self.method("sites/details")

    def get_site_yocto(self, site: str) -> Any:
        """Get the Yocto distros a site offers, per architecture"""
        return self.method(f"sites/{quote(site, safe='')}/yocto")

    def get_nodes(
        self, list_id: bool = False, site: str | None = None, **selections: str
    ) -> Any:
        """Get testbed nodes description

        :param list_id: return result in 'exp_list' format '3-12+35'
        :param site: restrict to site
        :param **selections: other selections than site
        """
        if site:
            selections["site"] = site

        url = f"nodes{'/ids' if list_id else ''}"
        if selections:
            # the order of parameters in the encoded string
            # will match the order of tuples list
            url += "?" + urlencode(sorted(list(selections.items())))
        return self.method(url)

    def submit_experiment(self, files: dict[str, Any]) -> Any:
        """Submit user experiment

        :param files: experiment description and firmware(s)
        :type files: dictionnary
        :returns JSONObject
        """
        return self.method("experiments", "post", files=files)

    def get_experiments(
        self, state: str = "Running", limit: int = 0, offset: int = 0
    ) -> Any:
        """Get user's experiment
        :returns JSONObject
        """
        queryset = f"state={state}&limit={limit}&offset={offset}"
        return self.method(f"experiments?{queryset}")

    def get_running_experiments(self) -> Any:
        """Get testbed running experiments"""
        return self.method("experiments/running")

    def get_experiment_info(self, expid: int, option: str = "") -> Any:
        """Get user experiment description.
        :param expid: experiment id submission (e.g. OAR scheduler)
        :param option: Restrict to some values:
            * '':            experiment submission
            * 'nodes':       nodes list
            * 'nodes_ids':   nodes id list: (1-34+72 format)
            * 'data':        experiment tar.gz with description and firmwares
            * 'deployment':  deployment info
        """
        assert option in ("", "nodes", "nodes_ids", "data", "deployment")

        url = f"experiments/{expid}"
        if option:
            url += f"/{option}"
        return self.method(url, raw=option == "data")

    def stop_experiment(self, expid: int) -> Any:
        """Stop user experiment.

        :param id: experiment id submission (e.g. OAR scheduler)
        """
        return self.method(f"experiments/{expid}", "delete")

    def reload_experiment(
        self, expid: int, exp_json: dict[str, str] | None = None
    ) -> Any:
        """Reload user experiment.

        :param expid: experiment id submission (e.g. OAR scheduler)
        :param exp_json: experiment duration and reservation configuration
        :returns JSONObject
        """
        url = f"experiments/{expid}/reload"
        return self.method(url, "post", json=exp_json)

    # Node commands

    def node_command(
        self,
        command: str,
        expid: int,
        nodes: list[str] | tuple[()] = (),
        option: str | None = None,
    ) -> Any:
        """Lanch 'command' on user experiment list nodes

        :param id: experiment id submission (e.g. OAR scheduler)
        :param nodes: list of nodes, if empty apply on all nodes
        :param opt: additional string to pass as option in the url
        :returns: dict
        """
        url = f"experiments/{expid}/nodes/{command}"
        if option:
            url += f"/{option}"
        return self.method(url, "post", json=nodes)

    def node_update(
        self, expid: int, files: dict[str, Any], binary: bool = False
    ) -> Any:
        """Launch update command (flash firmware) on user
        experiment list nodes

        :param id: experiment id submission (e.g. OAR scheduler)
        :param files: nodes list description and firmware
        :type files: dict
        :returns: dict
        """
        url = f"experiments/{expid}/nodes/flash"
        if binary:
            url += "/binary"
        return self.method(url, "post", files=files)

    def node_profile_load(self, expid: int, files: dict[str, Any]) -> Any:
        """Update profile with profile json on user
        experiment list nodes

        :param id: experiment id submission (e.g. OAR scheduler)
        :param files: nodes list description and firmware
        :type files: dict
        :returns: dict
        """
        return self.method(f"experiments/{expid}/nodes/monitoring", "post", files=files)

    # script
    def script_command(
        self,
        expid: int,
        command: str,
        files: dict[str, Any] | None = None,
        json: Any = None,
    ) -> Any:
        """Execute scripts on sites.

        :param expid: experiment id submission (e.g. OAR scheduler)
        :param command: in ('run', 'kill', 'status')
        :param files: 'run' only: script-site association and scripts content
        :param json: 'kill/status' only: sites list, may be empty for all sites
        """
        # Only json or files and for the correct command (inverted checks)
        assert json is not None or command in ("run",)
        assert files is not None or command in (
            "kill",
            "status",
        )

        url = f"experiments/{expid}/scripts/{command}"
        return self.method(url, "post", files=files, json=json)

    # Profile methods

    def get_profiles(self, archi: str | None = None) -> Any:
        """Get user's list profile description

        :returns JSONObject
        """
        url = "monitoring"
        if archi is not None:
            url += f"?archi={archi}"
        return self.method(url)

    def get_profile(self, name: str) -> Any:
        """Get user profile description.

        :param name: profile name
        :type name: string
        :returns JSONObject
        """
        return self.method(f"monitoring/{name}")

    def add_profile(self, profile: Any) -> Any:
        """Add user profile

        :param profile: profile description
        :type profile: JSONObject.
        """
        # dict has no __dict__ and load_profile gives a dict
        # requests wants a 'simple' type like dict
        profile = profile if isinstance(profile, dict) else profile.__dict__
        ret = self.method("monitoring", "post", json=profile)
        return ret

    def del_profile(self, name: str) -> Any:
        """Delete user profile

        :param profile_name: name
        :type profile_name: string
        """
        ret = self.method(f"monitoring/{name}", "delete")
        return ret

    # Streaming destinations methods

    def get_streaming_destinations(self) -> Any:
        """Destinations of the streamed measures of the user (no secrets)"""
        return self.method("user/streaming/destinations")

    def add_streaming_destination(self, destination: dict) -> Any:
        """Add a destination: name, url, auth, secret"""
        return self.method("user/streaming/destinations", "post", json=destination)

    def update_streaming_destination(self, destination: dict) -> Any:
        """Replace a destination; without secret, the stored one is kept"""
        return self.method(
            f"user/streaming/destinations/{destination['name']}",
            "put",
            json=destination,
        )

    def del_streaming_destination(self, name: str) -> Any:
        """Delete a destination, refused while a profile uses it"""
        return self.method(f"user/streaming/destinations/{name}", "delete")

    def test_streaming_destination(self, name: str) -> Any:
        """Send one test point to a destination, through the ingest proxy"""
        return self.method(
            urljoin(helpers.streaming_url(self.url), f"destinations/{name}/test"),
            "post",
        )

    def check_credential(self) -> bool:
        """Check that the credentials are valid"""
        try:
            self.method("user")
            return True
        except HTTPError as err:
            if err.code == 401:
                return False
            raise  # pragma no cover

    def get_user(self) -> Any:
        """The authenticated user"""
        return self.method("user")

    # personal tokens api

    def create_token(self, request: dict) -> Any:
        """Create a personal token with the password of the Basic auth:
        name, scopes, expires. The only answer that holds the token"""
        return self.method("auth/token", "post", json=request)

    def revoke_own_token(self) -> Any:
        """The token of the Bearer auth revokes itself"""
        return self.method("auth/token", "delete")

    def get_tokens(self) -> Any:
        """Valid tokens of the user, without their values (password only)"""
        return self.method("user/tokens")

    def revoke_token(self, jti: str) -> Any:
        """Revoke a token of the user by its id (password only)"""
        return self.method(f"user/tokens/{jti}", "delete")

    # ssh keys api

    def get_ssh_keys(self) -> Any:
        """Get user's registered ssh keys"""
        ret = self.method("user/keys")
        return ret

    def set_ssh_keys(self, ssh_keys_json: Any) -> None:
        """Set user's ssh keys"""
        self.method("user/keys", "post", json=ssh_keys_json, raw=True)

    # robot

    def robot_command(
        self, command: str, expid: int, nodes: list[str] | tuple[()] = ()
    ) -> Any:
        """Run 'status' on user experiment robot list nodes.

        :param id: experiment id submission (e.g. OAR scheduler)
        :param nodes: list of nodes, if empty apply on all nodes
        """
        assert command in ("status",)
        return self.method(f"experiments/{expid}/robots/{command}", "post", json=nodes)

    def robot_update_mobility(
        self, expid: int, name: str, nodes: list[str] | tuple[()] = ()
    ) -> Any:
        """Update mobility on user experiment robot list nodes.

        :param id: experiment id submission (e.g. OAR scheduler)
        :param nodes: list of nodes, if empty apply on all nodes
        """
        url = f"experiments/{expid}/robots/mobility/{name}"
        return self.method(url, "post", json=nodes)

    @classmethod
    def get_robot_mapfile(cls, site: str, mapfile: str) -> Any:
        """Download robot mapfile.

        :params site: Map info for site
        :params mapfile: select type in ('mapconfig', 'mapimage', 'dockconfig')
        :returns: Image content or json loaded structure
        """
        assert mapfile in ("map/config", "map/image", "dock/config")
        raw = mapfile in ("map/image",)

        api = cls(None, None)
        url = f"robots/{site}/{mapfile}"
        return api.method(url, raw=raw)

    def get_circuits(self, **selections: str) -> Any:
        """List circuits mobilities."""
        url = "mobilities/circuits"
        if selections:
            # the order of parameters in the encoded string
            # will match the order of tuples list
            url += "?" + urlencode(sorted(list(selections.items())))
        return self.method(url)

    def get_circuit(self, name: str) -> Any:
        """Get user mobilities."""
        return self.method(f"mobilities/circuits/{name}")

    def method(  # pylint:disable=too-many-arguments,too-many-positional-arguments
        self,
        url: str,
        method: str = "get",
        json: Any = None,
        files: dict[str, Any] | None = None,
        raw: bool = False,
    ) -> Any:
        """Call http `method` on iot-lab-url/'url'.

        :param url: url of API.
        :param method: request method
        :param json: send as 'post' json encoded data
        :param files: send as 'post' multipart data
        :param raw: Should data be loaded as json or not
        """
        assert method in ("get", "post", "put", "delete")
        assert (method in ("post", "put")) or (files is None and json is None)

        _url = urljoin(self.url, url)

        req = self._request(
            _url, method, timeout=self.timeout, auth=self.auth, json=json, files=files
        )
        if requests.codes.ok == req.status_code:
            return req.content if raw else req.json()
        if requests.codes.no_content == req.status_code:
            return None
        return self._raise_http_error(_url, req)

    @staticmethod
    def _request(
        url: str, method: str, timeout: float | None = None, **kwargs: Any
    ) -> requests.Response:
        """Call http `method` on 'url'

        :param url: url of API.
        :param method: request method
        :param timeout: seconds before an error, None: never
        :param **kwargs: requests.request additional arguments"""
        try:
            return requests.request(method, url, timeout=timeout, **kwargs)
        except Exception:  # show issue with old requests versions
            raise RuntimeError(sys.exc_info())

    @staticmethod
    def _raise_http_error(url: str, req: requests.Response) -> None:
        """Raises HTTP error for 'url' and 'req'"""
        # Indent req.text to pretty print it later
        indented_lines = ["\t" + line for line in req.text.splitlines(True)]
        msg = "\n" + "".join(indented_lines)
        raise HTTPError(url, req.status_code, msg, req.headers, None)

    @classmethod
    def get_sites(cls) -> Any:
        """Get testbed sites description
        May be run unauthicated

        :returns JSONObject
        """
        return cls._get_with_cache("sites")

    @classmethod
    def _get_with_cache(cls, url: str) -> Any:
        """Get resource from either cache or rest
        :returns JSONObject
        """
        try:
            return cls._cache[url]
        except KeyError:
            api = cls(None, None)  # unauthenticated request
            return cls._cache.setdefault(url, api.method(url))
