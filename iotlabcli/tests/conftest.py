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

"""Fixtures of the tests of the commands on a terminal"""

import pytest

from iotlabcli import rest
from iotlabcli.tests.views_test import DEPLOYMENT, RUNNING, WAITING


class FakeApi:  # pylint: disable=too-few-public-methods
    """Answers of the API, by request"""

    def __init__(self):
        self.answers = {}
        self.requests = []
        self.timeouts = set()

    def method(self, url, method="get", **_):
        """The answer to a request, an exception is raised"""
        request = f"{method} {url}"
        self.requests.append(request)
        answer = self.answers[request]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def api(monkeypatch):
    """An API with two experiments, a terminal of 80 columns without colors"""
    monkeypatch.setenv("TERM", "dumb")
    fake = FakeApi()
    fake.answers = {
        "get experiments/421337": RUNNING,
        "get experiments/421337/deployment": DEPLOYMENT,
        "get experiments/421340": WAITING,
    }

    def method(self, *args, **kwargs):
        fake.timeouts.add(self.timeout)
        return fake.method(*args, **kwargs)

    monkeypatch.setattr(rest.Api, "method", method)
    monkeypatch.setattr(
        "iotlabcli.auth.get_user_credentials", lambda *_: ("jdoe", "password")
    )
    monkeypatch.setattr(
        "iotlabcli.parser.common.sites_list", lambda: ["grenoble", "saclay"]
    )
    return fake
