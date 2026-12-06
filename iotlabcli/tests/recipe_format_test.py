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


"""Test the recipe format: translation, round trip, check errors"""

# pylint: disable=too-many-public-methods

import copy
import json
import os
from typing import Any

import yaml

from iotlabcli import experiment, helpers, recipe, recipe_format
from iotlabcli.tests.my_mock import CommandMock
from iotlabcli.tests.recipe_test import RecipeDir

NODE = "m3-{}.grenoble.iot-lab.info"

PHYSICAL: dict[str, Any] = {
    "name": "test",
    "duration": 20,
    "start": 1900000000,
    "nodes": [
        {"site": "grenoble", "archi": "m3", "ids": "1-3"},
        {"site": "grenoble", "archi": "m3", "ids": 4},
        {"site": "saclay", "archi": "a8", "ids": "1+3"},
    ],
    "firmwares": [
        {"file": "build/tutorial.elf", "nodes": [1, "m3-4.grenoble.iot-lab.info"]}
    ],
    "profiles": [{"name": "consumption", "nodes": ["grenoble,m3,1-2"]}],
    "images": [{"image": "docker.io/me/img:1", "nodes": [3]}],
    "scripts": [
        {"file": "scripts/run.sh", "config": "scripts/conf", "sites": ["grenoble"]},
        {"file": "scripts/run.sh", "sites": ["saclay"]},
    ],
    "associations": [
        {"kind": "mobility", "value": "circuit", "nodes": [2]},
        {"kind": "ipv6", "value": "2001::/64", "sites": ["saclay"]},
    ],
}

ALIAS: dict[str, Any] = {
    "name": "rpl-convergence",
    "duration": 30,
    "nodes": [
        {"alias": 10, "archi": "m3:at86rf231", "site": "grenoble"},
        {"alias": 2, "archi": "m3:at86rf231", "site": "lille", "mobile": True},
    ],
    "firmwares": [{"file": "build/rpl-node.elf", "nodes": [1, 2]}],
    "profiles": [{"name": "consumption", "nodes": [1]}],
}


def changed(base: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """Copy of `base` with `fields` replaced"""
    desc = copy.deepcopy(base)
    desc.update(fields)
    return desc


class TestToApi(CommandMock):
    """Translation of a recipe to the API description"""

    def test_detect(self):
        """API description: has 'type'"""
        self.assertTrue(recipe_format.is_recipe(PHYSICAL))
        self.assertFalse(recipe_format.is_recipe({"type": "physical"}))
        self.assertFalse(recipe_format.is_recipe([]))

    def test_physical(self):
        """Nodes, firmwares, profiles, images, scripts, other associations"""
        api = recipe_format.to_api(PHYSICAL)
        saclay = ["a8-1.saclay.iot-lab.info", "a8-3.saclay.iot-lab.info"]
        self.assertEqual(
            {
                "name": "test",
                "duration": 20,
                "reservation": 1900000000,
                "type": "physical",
                "nodes": [NODE.format(i) for i in range(1, 5)] + saclay,
                "firmwareassociations": [
                    {
                        "firmwarename": "build/tutorial.elf",
                        "nodes": [NODE.format(i) for i in range(1, 5)],
                    }
                ],
                "profileassociations": [
                    {
                        "profilename": "consumption",
                        "nodes": [NODE.format(1), NODE.format(2)],
                    }
                ],
                "associations": {
                    "mobility": [
                        {"mobilityname": "circuit", "nodes": [NODE.format(4)]}
                    ],
                    "image": [{"imagename": "docker.io/me/img:1", "nodes": saclay}],
                },
                "siteassociations": {
                    "ipv6": [{"ipv6name": "2001::/64", "sites": ["saclay"]}],
                    "script": [
                        {
                            "scriptname": "scripts/run.sh",
                            "sites": ["grenoble", "saclay"],
                        }
                    ],
                    "scriptconfig": [
                        {"scriptconfigname": "scripts/conf", "sites": ["grenoble"]}
                    ],
                },
                "profiles": None,
                "mobilities": None,
            },
            api,
        )
        self.assertEqual([], recipe.validate_api(api))

    def test_alias(self):
        """Alias entries numbered from 1, mobile False by default"""
        api = recipe_format.to_api(ALIAS)
        self.assertEqual("alias", api["type"])
        self.assertEqual(None, api["reservation"])
        first, second = api["nodes"]
        self.assertEqual(("1", 10), (first["alias"], first["nbnodes"]))
        self.assertEqual(("2", 2), (second["alias"], second["nbnodes"]))
        self.assertFalse(first["properties"]["mobile"])
        self.assertEqual(
            {"archi": "m3:at86rf231", "site": "lille", "mobile": True},
            second["properties"],
        )
        self.assertEqual(
            [{"firmwarename": "build/rpl-node.elf", "nodes": ["1", "2"]}],
            api["firmwareassociations"],
        )
        self.assertEqual(
            [{"profilename": "consumption", "nodes": ["1"]}], api["profileassociations"]
        )
        self.assertEqual(None, api["associations"])
        self.assertEqual(None, api["siteassociations"])
        minimal = recipe_format.to_api({"duration": 1, "nodes": ALIAS["nodes"]})
        self.assertEqual(None, minimal["firmwareassociations"])
        self.assertEqual(None, minimal["name"])

    def test_same_file_merged(self):
        """Two entries of the same firmware are one association"""
        desc = changed(
            ALIAS,
            firmwares=[
                {"file": "a.elf", "nodes": [1]},
                {"file": "a.elf", "nodes": [2]},
            ],
        )
        self.assertEqual(
            [{"firmwarename": "a.elf", "nodes": ["1", "2"]}],
            recipe_format.to_api(desc)["firmwareassociations"],
        )


class TestFromApi(CommandMock):
    """Translation of the API description to a recipe"""

    def test_from_api_physical(self):
        """Nodes grouped by site, archi and associations"""
        api = recipe_format.to_api(PHYSICAL)
        back = recipe_format.from_api(api)
        self.assertEqual(
            [
                {"site": "grenoble", "archi": "m3", "ids": "1-2"},
                {"site": "grenoble", "archi": "m3", "ids": 3},
                {"site": "grenoble", "archi": "m3", "ids": 4},
                {"site": "saclay", "archi": "a8", "ids": "1+3"},
            ],
            back["nodes"],
        )
        self.assertEqual(
            [{"file": "build/tutorial.elf", "nodes": [1, 2, 3]}], back["firmwares"]
        )
        self.assertEqual(
            [
                {
                    "file": "scripts/run.sh",
                    "config": "scripts/conf",
                    "sites": ["grenoble"],
                },
                {"file": "scripts/run.sh", "sites": ["saclay"]},
            ],
            back["scripts"],
        )
        self.assertEqual(
            [
                {"kind": "mobility", "value": "circuit", "nodes": [3]},
                {"kind": "ipv6", "value": "2001::/64", "sites": ["saclay"]},
            ],
            back["associations"],
        )
        self.assertEqual(1900000000, back["start"])
        self.assertEqual(recipe_format.to_api(back), api)

    def test_from_api_alias(self):
        """Alias entries, mobile only when true"""
        back = recipe_format.from_api(recipe_format.to_api(ALIAS))
        self.assertEqual(ALIAS, back)


class TestRoundTrip(RecipeDir, CommandMock):
    """submit --print-yaml then load submits the JSON of --print-json"""

    def setUp(self):
        RecipeDir.setUp(self)
        CommandMock.setUp(self)

    def tearDown(self):
        CommandMock.tearDown(self)
        RecipeDir.tearDown(self)

    def _round_trip(self, resources_fct, sites_assocs=()):
        """Compare --print-json with what load submits from --print-yaml"""
        experiment.AliasNodes._alias = 0  # pylint: disable=protected-access
        exp = experiment.submit_experiment(
            self.api, "rt", 20, resources_fct(), None, True, list(sites_assocs)
        )
        print_json = json.loads(helpers.json_dumps(exp))
        text = recipe.yaml_dumps(exp)
        self.assertNotIn("firmwareassociations", text)
        for name, content in (
            ("r.yml", text),
            ("r.json", json.dumps(yaml.safe_load(text))),
        ):
            path = os.path.join(self.tmp, name)
            with open(path, "w") as _fd:
                _fd.write(content)
            experiment.load_experiment(self.api, path)
            files = self.api.submit_experiment.call_args[0][0]
            self.assertEqual(print_json, json.loads(files[experiment.EXP_FILENAME]))

    def test_round_trip_physical(self):
        """Physical: firmwares, profiles, images, other associations, scripts"""
        fw1, fw2 = self.write("fw1.elf", b"1"), self.write("fw2.elf", b"2")
        script, conf = self.write("run.sh", b"#!/bin/sh"), self.write("conf", b"A=1")
        grenoble = [NODE.format(i) for i in (1, 2, 3, 5, 10)]

        def resources():
            return [
                experiment.exp_resources(grenoble[:3], fw1, "consumption"),
                experiment.exp_resources(grenoble[3:], fw2, None, mobility="circuit"),
                experiment.exp_resources(
                    ["a8-1.saclay.iot-lab.info"], None, None, image="docker.io/me/i:1"
                ),
            ]

        sites = [
            experiment.site_association("grenoble", script=script, scriptconfig=conf),
            experiment.site_association("saclay", script=script, ipv6="2001::/64"),
        ]
        self._round_trip(resources, sites)

    def test_round_trip_alias(self):
        """Alias experiment"""
        fw1 = self.write("fw1.elf", b"1")

        def resources():
            return [
                experiment.exp_resources(
                    experiment.AliasNodes(10, "grenoble", "m3:at86rf231"), fw1, "p1"
                ),
                experiment.exp_resources(
                    experiment.AliasNodes(2, "lille", "m3:at86rf231", True), fw1
                ),
                experiment.exp_resources(
                    experiment.AliasNodes(1, "lille", "a8:at86rf231"), None, "p2"
                ),
            ]

        self._round_trip(resources)


class TestRecipeErrors(RecipeDir):
    """check of recipes: field path and problem, JSON and YAML"""

    def errors(self, desc: dict[str, Any]) -> list[str]:
        """Errors of a recipe, the same in JSON and in YAML"""
        found = []
        for name, text in (
            ("e.json", json.dumps(desc)),
            ("e.yml", yaml.safe_dump(desc)),
        ):
            path = self.write(name, text)
            try:
                recipe.check(path)
                found.append([])
            except ValueError as err:
                lines = str(err).splitlines()
                self.assertEqual(f"{path}: invalid experiment description:", lines[0])
                found.append([line.strip() for line in lines[1:]])
        self.assertEqual(found[0], found[1])
        return found[0]

    def test_valid(self):
        """Valid recipes and their files"""
        for name in ("build/tutorial.elf", "scripts/run.sh", "scripts/conf"):
            self.write(name)
        self.assertEqual([], self.errors(PHYSICAL))
        self.write("build/rpl-node.elf")
        self.assertEqual([], self.errors(ALIAS))
        res = recipe.check(self.write("r.yml", yaml.safe_dump(ALIAS)))
        self.assertEqual(
            {"build/rpl-node.elf": os.path.join(self.tmp, "build", "rpl-node.elf")},
            res["files"],
        )

    def test_missing_file(self):
        """Files relative to the recipe, named by the recipe field"""
        self.assertEqual(
            [
                "firmwares[0].file: file not found: "
                + os.path.join(self.tmp, "build", "rpl-node.elf")
            ],
            self.errors(ALIAS),
        )

    def test_schema_errors(self):
        """Missing, unknown and invalid fields"""
        desc = changed(ALIAS, type_="x", start="now")
        del desc["duration"]
        desc["nodes"][0]["archi"] = "m3"
        desc["firmwares"][0]["file"] = "a.b.elf"
        self.assertEqual(
            [
                "duration: missing required field",
                "type_: unknown field (allowed: name, duration, start, nodes, "
                "firmwares, profiles, images, scripts, associations)",
                "start: expected integer, got string 'now'",
                "nodes[0].archi: 'm3' is invalid, archi:radio, e.g. m3:at86rf231",
                "firmwares[0].file: 'a.b.elf' is invalid, a file name of letters, "
                "digits, '_' and '-' with one extension at most, e.g. tutorial_m3.elf",
            ],
            self.errors(desc),
        )

    def test_physical_entry_errors(self):
        """Physical entries: required fields, ids"""
        desc = changed(
            PHYSICAL,
            nodes=[
                {"site": "grenoble", "archi": "m3:at86rf231", "ids": "1,2"},
                {"site": "grenoble", "ids": 3},
            ],
        )
        self.assertEqual(
            [
                "nodes[0].archi: 'm3:at86rf231' is invalid, the node type of the node "
                "addresses, e.g. m3, a8",
                "nodes[0].ids: '1,2' is invalid, node numbers such as 1-5+8",
                "nodes[1].archi: missing required field",
            ],
            self.errors(desc),
        )

    def test_entries_errors(self):
        """Mixed entries, bad range, nodes given twice"""
        mixed = changed(ALIAS, nodes=ALIAS["nodes"] + PHYSICAL["nodes"][:1])
        self.assertEqual(
            ["nodes[2]: alias and site/archi/ids entries mixed"], self.errors(mixed)
        )
        desc = changed(
            PHYSICAL,
            nodes=[
                {"site": "grenoble", "archi": "m3", "ids": "3-2"},
                {"site": "grenoble", "archi": "m3", "ids": "1-4"},
                {"site": "grenoble", "archi": "m3", "ids": 4},
            ],
        )
        self.assertEqual(
            [
                "nodes[0].ids: Invalid nodes list: 3-2 ([0-9+-])",
                f"nodes[2]: {NODE.format(4)} is already in nodes[1]",
            ],
            self.errors(desc),
        )

    def test_reference_errors(self):
        """References of the associations"""
        desc = changed(
            PHYSICAL,
            firmwares=[
                {"file": "a.elf", "nodes": [1, 4, "grenoble,m3,9", "grenoble,m3"]},
                {"file": "b.elf", "nodes": [NODE.format(1)]},
            ],
            profiles=[{"name": "p", "nodes": [0]}],
        )
        self.assertEqual(
            [
                "profiles[0].nodes[0]: must be >= 1, got 0",
            ],
            self.errors(desc),
        )
        desc["profiles"][0]["nodes"] = [1]
        self.assertEqual(
            [
                "firmwares[0].nodes[1]: no entry 4 in nodes (1 to 3)",
                f"firmwares[0].nodes[2]: {NODE.format(9)} not in the nodes of the "
                "experiment",
                "firmwares[0].nodes[3]: 'grenoble,m3' is not site,archi,ids",
                f"firmwares[1].nodes[0]: {NODE.format(1)} is already associated in "
                "firmwares[0]",
            ],
            self.errors(desc),
        )
        alias = changed(ALIAS, profiles=[{"name": "p", "nodes": ["grenoble,m3,1"]}])
        self.assertEqual(
            [
                "profiles[0].nodes[0]: 'grenoble,m3,1', an alias experiment names "
                "entries by number"
            ],
            self.errors(alias),
        )

    def test_associations_errors(self):
        """Generic associations and scripts"""
        desc = changed(
            PHYSICAL,
            associations=[
                {"kind": "image", "value": "x", "nodes": [1]},
                {"kind": "script", "value": "x", "sites": ["lille"]},
                {"kind": "ipv6", "value": "x"},
                {"kind": "mobility", "value": "a", "nodes": [1]},
                {"kind": "mobility", "value": "b", "nodes": ["grenoble,m3,1"]},
            ],
            scripts=[
                {"file": "a.sh", "sites": ["grenoble"]},
                {"file": "b.sh", "sites": ["lille", "grenoble"]},
            ],
        )
        self.assertEqual(
            [
                "associations[0].kind: use the field images",
                "associations[1].kind: use the field scripts",
                "associations[2]: needs nodes or sites, one of them",
                "scripts[1].sites: 'grenoble' already has a script in scripts[0]",
                f"associations[4].nodes[0]: {NODE.format(1)} is already associated "
                "in associations[3]",
            ],
            self.errors(desc),
        )

    def test_repeated_node(self):
        """A node given twice in one association"""
        desc = changed(
            PHYSICAL,
            firmwares=[{"file": "a.elf", "nodes": [1, "grenoble,m3,2"]}],
        )
        self.assertEqual(
            [f"firmwares[0].nodes[1]: {NODE.format(2)} is given twice in firmwares[0]"],
            self.errors(desc),
        )

    def test_script_sites_first_label(self):
        """Script sites compared on their first label"""
        desc = changed(
            PHYSICAL,
            scripts=[
                {"file": "a.sh", "sites": ["grenoble"]},
                {"file": "b.sh", "sites": ["grenoble.iot-lab.info"]},
            ],
        )
        self.assertEqual(
            ["scripts[1].sites: 'grenoble' already has a script in scripts[0]"],
            self.errors(desc),
        )

    def test_format_detection(self):
        """API fields without type, type in a recipe"""
        api_like = {"duration": 20, "reservation": None, "nodes": [NODE.format(1)]}
        self.assertEqual(
            ["(top level): missing field type (API description?)"],
            self.errors(api_like),
        )
        alias_like = {"duration": 20, "nodes": [{"alias": "1", "nbnodes": 2}]}
        self.assertEqual(
            ["(top level): missing field type (API description?)"],
            self.errors(alias_like),
        )
        for desc in (changed(PHYSICAL, type="physical"), changed(ALIAS, type="alias")):
            del desc["firmwares"]
            self.assertEqual(
                ["type: type is a field of the API description, not of a recipe"],
                self.errors(desc),
            )

    def test_merged_values_unique(self):
        """The API association lists a node once"""
        desc = changed(
            ALIAS,
            firmwares=[
                {"file": "a.elf", "nodes": [1]},
                {"file": "a.elf", "nodes": [1]},
            ],
        )
        self.assertEqual(
            [{"firmwarename": "a.elf", "nodes": ["1"]}],
            recipe_format.to_api(desc)["firmwareassociations"],
        )
