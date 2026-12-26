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

"""Requests of the view of an experiment"""

from typing import Any
from urllib.error import HTTPError

from iotlabcli import experiment
from iotlabcli.parser import common, views


def deployment(api: Any, exp: dict[str, Any]) -> dict[str, list[str]] | None:
    """Nodes per result of the deployment of an experiment given by the API.
    None before its start, and when the API does not give them: the rest of
    the experiment is shown"""
    try:
        if views.started(exp):
            return experiment.get_experiment(api, exp["id"], "deployment")
    except (HTTPError, RuntimeError, *common.UNKNOWN_RESULT):
        pass
    return None
