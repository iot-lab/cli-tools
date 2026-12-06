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


"""Test the iotlabcli.recipe module: schema checker, check, relative paths"""

# pylint: disable=too-many-public-methods

import copy
import json
import os
import tempfile
import unittest
from typing import Any

from iotlabcli import experiment, recipe
from iotlabcli.tests.my_mock import CommandMock

NODE = "m3-{}.grenoble.iot-lab.info"

PHYSICAL: dict[str, Any] = {
    "name": "test",
    "duration": 20,
    "reservation": None,
    "type": "physical",
    "nodes": [NODE.format(1), NODE.format(2), NODE.format(3)],
    "firmwareassociations": [
        {"firmwarename": "tutorial.elf", "nodes": [NODE.format(1), NODE.format(2)]}
    ],
    "profileassociations": [{"profilename": "consumption", "nodes": [NODE.format(1)]}],
    "associations": {
        "mobility": [{"mobilityname": "circuit", "nodes": [NODE.format(3)]}]
    },
    "siteassociations": {
        "script": [{"scriptname": "script.sh", "sites": ["grenoble"]}],
        "scriptconfig": [{"scriptconfigname": "scriptconfig", "sites": ["grenoble"]}],
    },
    "profiles": None,
    "mobilities": None,
}

ALIAS: dict[str, Any] = {
    "duration": 30,
    "type": "alias",
    "nodes": [
        {
            "alias": "1",
            "nbnodes": 10,
            "properties": {
                "archi": "m3:at86rf231",
                "site": "grenoble",
                "mobile": False,
            },
        },
        {
            "alias": 2,
            "nbnodes": 1,
            "properties": {"archi": "a8:at86rf231", "site": "saclay"},
        },
    ],
    "firmwareassociations": [{"firmwarename": "build/rpl-node.elf", "nodes": ["1"]}],
    "profileassociations": [{"profilename": "consumption", "nodes": [2]}],
}


def errors_of(desc: Any) -> list[str]:
    """Errors of a description"""
    return recipe.validate(desc)


def changed(base: dict[str, Any], **fields: Any) -> dict[str, Any]:
    """Copy of `base` with `fields` replaced, None values removed"""
    desc = copy.deepcopy(base)
    desc.update(fields)
    return desc


class TestSchemaChecker(unittest.TestCase):
    """The checker driven by the JSON schema"""

    def test_schema_keywords_supported(self):
        """Every keyword of the shipped schema is known by the checker"""
        checker = recipe.SchemaChecker(recipe.load_schema())
        self.assertEqual(set(), checker.unsupported())
        recipe_schema = recipe.load_schema(recipe.RECIPE_SCHEMA_FILE)
        self.assertEqual(set(), recipe.SchemaChecker(recipe_schema).unsupported())
        self.assertEqual({"oneOf"}, recipe.SchemaChecker({"oneOf": []}).unsupported())

    def test_keywords_apply_to_their_type(self):
        """Object keywords ignore other types, const, unknown keywords"""
        checker = recipe.SchemaChecker(
            {"required": ["a"], "properties": {"a": {"const": 1}}, "minimum": 2}
        )
        self.assertEqual([], checker.errors("text"))
        self.assertEqual(["a: must be 1"], checker.errors({"a": 2}))
        self.assertEqual(["(top level): must be >= 2, got 1"], checker.errors(1))

    def test_valid(self):
        """Valid physical, alias and minimal descriptions"""
        self.assertEqual([], errors_of(PHYSICAL))
        self.assertEqual([], errors_of(ALIAS))
        minimal = {"duration": 1, "type": "physical", "nodes": [NODE.format(1)]}
        self.assertEqual([], errors_of(minimal))

    def test_valid_test_exp_json(self):
        """The description of the load tests is valid"""
        with open(os.path.join(os.path.dirname(__file__), "test_exp.json")) as _fd:
            self.assertEqual([], errors_of(json.load(_fd)))

    def test_top_level(self):
        """Not a mapping, missing and unknown fields"""
        self.assertEqual(["(top level): expected object, got array []"], errors_of([]))
        desc = changed(PHYSICAL, foo=1)
        del desc["duration"]
        errors = errors_of(desc)
        self.assertEqual("duration: missing required field", errors[0])
        self.assertTrue(errors[1].startswith("foo: unknown field (allowed: name,"))

    def test_types(self):
        """Wrong types, a boolean is not an integer"""
        self.assertEqual(
            ["duration: expected integer, got string '20'"],
            errors_of(changed(PHYSICAL, duration="20")),
        )
        self.assertEqual(
            ["duration: expected integer, got boolean True"],
            errors_of(changed(PHYSICAL, duration=True)),
        )
        self.assertEqual(
            ["reservation: expected integer or null, got number 1.5"],
            errors_of(changed(PHYSICAL, reservation=1.5)),
        )
        long_name = "x" * 50
        self.assertEqual(
            [f"name: expected string or null, got array ['{'x' * 35}..."],
            errors_of(changed(PHYSICAL, name=[long_name])),
        )

    def test_values(self):
        """minimum, enum, pattern, minItems, minLength"""
        self.assertEqual(
            ["duration: must be >= 1, got 0"], errors_of(changed(PHYSICAL, duration=0))
        )
        self.assertEqual(
            ["type: 'mixed' is not one of physical, alias"],
            errors_of(changed(PHYSICAL, type="mixed")),
        )
        self.assertEqual(
            ["name: 'my test' is invalid, letters, digits, '_' and '-' only"],
            errors_of(changed(PHYSICAL, name="my test")),
        )
        self.assertEqual(
            ["nodes: needs at least 1 item(s)"], errors_of(changed(PHYSICAL, nodes=[]))
        )
        alias = copy.deepcopy(ALIAS)
        alias["nodes"][0]["properties"]["site"] = ""
        self.assertEqual(
            ["nodes[0].properties.site: must not be empty"], errors_of(alias)
        )

    def test_physical_nodes(self):
        """Physical nodes are node addresses"""
        desc = changed(PHYSICAL, nodes=[NODE.format(1), "m3-1", {"alias": "1"}])
        self.assertEqual(
            [
                "nodes[1]: 'm3-1' is invalid, a node address such as "
                "m3-1.grenoble.iot-lab.info",
                "nodes[2]: expected string, got object {'alias': '1'}",
            ],
            errors_of(desc),
        )

    def test_alias_nodes(self):
        """Alias nodes: required fields, archi pattern, no other field"""
        alias = copy.deepcopy(ALIAS)
        del alias["nodes"][0]["nbnodes"]
        alias["nodes"][1]["properties"]["archi"] = "m3"
        alias["nodes"][1]["count"] = 3
        self.assertEqual(
            [
                "nodes[0].nbnodes: missing required field",
                "nodes[1].count: unknown field (allowed: alias, nbnodes, properties)",
                "nodes[1].properties.archi: 'm3' is invalid, archi:radio, "
                "e.g. m3:at86rf231",
            ],
            sorted(errors_of(alias)),
        )
        self.assertEqual(
            ["nodes[0]: expected object, got string 'm3-1.grenoble.iot-lab.info'"],
            errors_of(changed(ALIAS, nodes=[NODE.format(1)])),
        )

    def test_associations_structure(self):
        """Association items, named associations"""
        desc = changed(
            PHYSICAL,
            firmwareassociations=[{"firmwarename": "a b.elf", "nodes": []}],
            associations={"mobility": [{"mobilityname": 3, "nodes": [NODE.format(3)]}]},
        )
        self.assertEqual(
            [
                "firmwareassociations[0].firmwarename: 'a b.elf' is invalid, a file "
                "name of letters, digits, '_' and '-' with one extension at most, "
                "e.g. tutorial_m3.elf",
                "firmwareassociations[0].nodes: needs at least 1 item(s)",
                "associations.mobility[0].mobilityname: expected string, got integer 3",
            ],
            errors_of(desc),
        )


class TestConsistency(unittest.TestCase):
    """Checks of the description that the schema cannot express"""

    def test_duplicated_nodes(self):
        """A node or an alias given twice"""
        desc = changed(PHYSICAL, nodes=[NODE.format(1), NODE.format(1)])
        self.assertEqual(
            ["nodes[1]: 'm3-1.grenoble.iot-lab.info' is given twice"], errors_of(desc)
        )
        alias = copy.deepcopy(ALIAS)
        alias["nodes"][1]["alias"] = 1
        self.assertEqual(["nodes[1]: '1' is given twice"], errors_of(alias))

    def test_named_fields(self):
        """<kind>name of associations and site associations"""
        desc = changed(
            PHYSICAL,
            associations={"image": [{"name": "img", "nodes": [NODE.format(1)]}]},
            siteassociations={"script": [{"script": "a.sh", "sites": ["grenoble"]}]},
        )
        self.assertEqual(
            [
                "associations.image[0]: expected the fields imagename and nodes, "
                "got name, nodes",
                "siteassociations.script[0]: expected the fields scriptname and "
                "sites, got script, sites",
            ],
            errors_of(desc),
        )

    def test_association_nodes(self):
        """Nodes of the associations: in the experiment, once per kind"""
        desc = changed(
            PHYSICAL,
            firmwareassociations=[
                {"firmwarename": "a.elf", "nodes": [NODE.format(1), NODE.format(9)]},
                {"firmwarename": "b.elf", "nodes": [NODE.format(1)]},
            ],
        )
        self.assertEqual(
            [
                "firmwareassociations[0].nodes[1]: 'm3-9.grenoble.iot-lab.info' is "
                "not a node of the experiment",
                "firmwareassociations[1].nodes[0]: 'm3-1.grenoble.iot-lab.info' is "
                "already associated in firmwareassociations[0]",
            ],
            errors_of(desc),
        )
        alias = changed(ALIAS, profileassociations=[{"profilename": "p", "nodes": [3]}])
        self.assertEqual(
            ["profileassociations[0].nodes[0]: '3' is not a node of the experiment"],
            errors_of(alias),
        )

    def test_script_sites(self):
        """One script per site, a script configuration needs a script"""
        desc = changed(
            PHYSICAL,
            siteassociations={
                "script": [
                    {"scriptname": "a.sh", "sites": ["grenoble"]},
                    {"scriptname": "b.sh", "sites": ["grenoble"]},
                ],
                "scriptconfig": [{"scriptconfigname": "conf", "sites": ["lille"]}],
            },
        )
        self.assertEqual(
            [
                "siteassociations.script[1].sites: only one per site, 'grenoble' "
                "given twice",
                "siteassociations.scriptconfig: 'lille' has no script",
            ],
            errors_of(desc),
        )

    def test_script_sites_first_label(self):
        """Sites compared on their first label, as the server does"""
        desc = changed(
            PHYSICAL,
            siteassociations={
                "script": [
                    {"scriptname": "a.sh", "sites": ["grenoble"]},
                    {"scriptname": "b.sh", "sites": ["grenoble.iot-lab.info"]},
                ]
            },
        )
        self.assertEqual(
            [
                "siteassociations.script[1].sites: only one per site, 'grenoble' "
                "given twice"
            ],
            errors_of(desc),
        )

    def test_script_file_names(self):
        """Script names are file names once their directory is removed"""
        desc = changed(
            PHYSICAL,
            siteassociations={
                "script": [{"scriptname": "../run me.sh", "sites": ["x"]}]
            },
        )
        self.assertEqual(
            [
                "siteassociations.script[0].scriptname: '../run me.sh' is invalid, a "
                "file name of letters, digits, '_' and '-' with one extension at most"
            ],
            errors_of(desc),
        )
        desc["siteassociations"]["script"][0]["scriptname"] = "../scripts/run.sh"
        self.assertEqual([], errors_of(desc))


class RecipeDir(unittest.TestCase):
    """Recipes and their files in a temporary directory"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()  # pylint: disable=consider-using-with
        self.tmp = self._tmp.name
        self._cwd = os.getcwd()

    def tearDown(self):
        os.chdir(self._cwd)
        self._tmp.cleanup()

    def write(self, relpath: str, content: str | bytes = b"content") -> str:
        """Write a file in the temporary directory, return its path"""
        path = os.path.join(self.tmp, relpath)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        mode = "wb" if isinstance(content, bytes) else "w"
        with open(path, mode) as _fd:
            _fd.write(content)
        return path

    def write_recipe(self, relpath: str, desc: dict[str, Any]) -> str:
        """Write a JSON recipe"""
        return self.write(relpath, json.dumps(desc))


class TestCheck(RecipeDir):
    """iotlab-experiment check"""

    def test_check_valid(self):
        """Valid recipe, files relative to the recipe"""
        for name in ("tutorial.elf", "script.sh", "scriptconfig"):
            self.write(f"recipes/{name}")
        path = self.write_recipe("recipes/exp.json", PHYSICAL)
        res = recipe.check(path)
        self.assertEqual(path, res["file"])
        self.assertTrue(res["valid"])
        self.assertEqual(
            os.path.join(self.tmp, "recipes", "tutorial.elf"),
            res["files"]["tutorial.elf"],
        )

    def test_check_errors(self):
        """All the errors are listed, with the path of the recipe"""
        path = self.write_recipe("exp.json", changed(PHYSICAL, duration=0, name="a b"))
        with self.assertRaises(ValueError) as err:
            recipe.check(path)
        self.assertEqual(
            f"{path}: invalid experiment description:\n"
            "  name: 'a b' is invalid, letters, digits, '_' and '-' only\n"
            "  duration: must be >= 1, got 0",
            str(err.exception),
        )

    def test_check_missing_files(self):
        """Files not found at their path"""
        self.write("tutorial.elf")
        path = self.write_recipe("recipes/exp.json", ALIAS)
        with self.assertRaises(ValueError) as err:
            recipe.check(path, [os.path.join(self.tmp, "tutorial.elf")])
        self.assertIn("files list ['build/rpl-node.elf']", str(err.exception))

        with self.assertRaises(ValueError) as err:
            recipe.check(path)
        missing = os.path.join(self.tmp, "recipes", "build", "rpl-node.elf")
        self.assertEqual(
            f"{path}: invalid experiment description:\n"
            f"  firmwareassociations[0].firmwarename: file not found: {missing}",
            str(err.exception),
        )

        self.write("out/rpl-node.elf")
        res = recipe.check(path, [os.path.join(self.tmp, "out", "rpl-node.elf")])
        self.assertTrue(res["valid"])

    def test_check_unreadable(self):
        """Invalid JSON, not a mapping, missing file"""
        path = self.write("exp.json", "{'duration': 20}")
        self.assertRaisesRegex(
            ValueError, "exp.json: invalid JSON: ", recipe.check, path
        )
        path = self.write("list.json", "[]")
        self.assertRaisesRegex(
            ValueError,
            "list.json: the description must be a mapping",
            recipe.check,
            path,
        )
        self.assertRaises(IOError, recipe.check, os.path.join(self.tmp, "none.json"))


class TestLoadRelativePaths(RecipeDir, CommandMock):
    """iotlab-experiment load: files relative to the recipe file"""

    def setUp(self):
        RecipeDir.setUp(self)
        CommandMock.setUp(self)

    def tearDown(self):
        CommandMock.tearDown(self)
        RecipeDir.tearDown(self)

    def submitted(self) -> tuple[dict[str, Any], dict[str, Any]]:
        """Description and files submitted"""
        files = dict(self.api.submit_experiment.call_args[0][0])
        desc = json.loads(files.pop(experiment.EXP_FILENAME))
        return desc, files

    def test_recipe_in_another_directory(self):
        """Firmware in a sub directory of the recipe, submitted by its basename"""
        self.write("recipes/build/rpl-node.elf", b"rpl")
        path = self.write_recipe("recipes/rpl.json", ALIAS)

        experiment.load_experiment(self.api, path)
        desc, files = self.submitted()
        self.assertEqual({"rpl-node.elf": b"rpl"}, files)
        self.assertEqual(
            [{"firmwarename": "rpl-node.elf", "nodes": ["1"]}],
            desc["firmwareassociations"],
        )

    def test_list_overrides(self):
        """-l replaces the path of the file with the same basename"""
        self.write("recipes/build/rpl-node.elf", b"rpl")
        other = self.write("out/rpl-node.elf", b"other")
        path = self.write_recipe("recipes/rpl.json", ALIAS)

        experiment.load_experiment(self.api, path, [other])
        _, files = self.submitted()
        self.assertEqual({"rpl-node.elf": b"other"}, files)

    def test_recipe_in_current_directory(self):
        """Old behaviour: files in the current directory"""
        os.chdir(self.tmp)
        for name in ("tutorial.elf", "script.sh", "scriptconfig"):
            self.write(name, name.encode())
        self.write_recipe("exp.json", PHYSICAL)

        experiment.load_experiment(self.api, "exp.json")
        desc, files = self.submitted()
        self.assertEqual(
            {"tutorial.elf", "script.sh", "scriptconfig"}, set(files.keys())
        )
        expected = changed(PHYSICAL)
        self.assertEqual(expected["siteassociations"], desc["siteassociations"])
        self.assertEqual(expected["firmwareassociations"], desc["firmwareassociations"])

    def test_same_basename(self):
        """Two firmwares with the same basename, merged or renamed"""
        self.write("a/fw.elf", b"same")
        self.write("b/fw.elf", b"same")
        self.write("c/fw.elf", b"different")
        desc = changed(
            PHYSICAL,
            firmwareassociations=[
                {"firmwarename": "a/fw.elf", "nodes": [NODE.format(1)]},
                {"firmwarename": "b/fw.elf", "nodes": [NODE.format(2)]},
                {"firmwarename": "c/fw.elf", "nodes": [NODE.format(3)]},
            ],
            siteassociations=None,
        )
        path = self.write_recipe("exp.json", desc)

        experiment.load_experiment(self.api, path)
        sent, files = self.submitted()
        self.assertEqual(2, len(files))
        renamed = [name for name in files if name != "fw.elf"][0]
        self.assertTrue(renamed.endswith("_fw.elf"))
        self.assertEqual(
            [
                {"firmwarename": renamed, "nodes": [NODE.format(3)]},
                {"firmwarename": "fw.elf", "nodes": [NODE.format(1), NODE.format(2)]},
            ],
            sent["firmwareassociations"],
        )

    def test_load_missing_files(self):
        """load reports the missing files like check"""
        path = self.write_recipe("recipes/rpl.json", ALIAS)
        missing = os.path.join(self.tmp, "recipes", "build", "rpl-node.elf")
        with self.assertRaises(ValueError) as err:
            experiment.load_experiment(self.api, path)
        self.assertEqual(
            f"{path}: invalid experiment description:\n"
            f"  firmwareassociations[0].firmwarename: file not found: {missing}",
            str(err.exception),
        )
        self.api.submit_experiment.assert_not_called()

    def test_list_matches_two_files(self):
        """A -l basename matching two files of the recipe"""
        self.write("a/fw.elf")
        self.write("b/fw.elf")
        desc = changed(
            PHYSICAL,
            firmwareassociations=[
                {"firmwarename": "a/fw.elf", "nodes": [NODE.format(1)]},
                {"firmwarename": "b/fw.elf", "nodes": [NODE.format(2)]},
            ],
            siteassociations=None,
        )
        path = self.write_recipe("exp.json", desc)
        self.assertRaisesRegex(
            ValueError,
            "-l out/fw.elf matches several files of the recipe: a/fw.elf, b/fw.elf",
            experiment.load_experiment,
            self.api,
            path,
            ["out/fw.elf"],
        )

    def test_invalid_recipe_not_submitted(self):
        """load checks the description before reading the files"""
        path = self.write_recipe("exp.json", changed(PHYSICAL, duration="20"))
        self.assertRaisesRegex(
            ValueError,
            "duration: expected integer",
            experiment.load_experiment,
            self.api,
            path,
        )
        self.api.submit_experiment.assert_not_called()


class TestYaml(RecipeDir, CommandMock):
    """YAML descriptions"""

    RECIPE = """\
# rpl.yml: comments are allowed
duration: 30
type: alias
nodes:
  - alias: 1
    nbnodes: 10
    properties: {archi: "m3:at86rf231", site: grenoble}
firmwareassociations:
  - firmwarename: build/rpl-node.elf
    nodes: [1]
"""

    def setUp(self):
        RecipeDir.setUp(self)
        CommandMock.setUp(self)

    def tearDown(self):
        CommandMock.tearDown(self)
        RecipeDir.tearDown(self)

    def test_check_and_load_yaml(self):
        """check and load the API description in YAML"""
        self.write("recipes/build/rpl-node.elf", b"rpl")
        for ext in ("yml", "yaml"):
            path = self.write(f"recipes/rpl.{ext}", self.RECIPE)
            self.assertTrue(recipe.check(path)["valid"])
            experiment.load_experiment(self.api, path)
            files = self.api.submit_experiment.call_args[0][0]
            desc = json.loads(files[experiment.EXP_FILENAME])
            self.assertEqual(30, desc["duration"])
            self.assertEqual(b"rpl", files["rpl-node.elf"])

    def test_invalid_yaml(self):
        """YAML syntax error"""
        path = self.write("exp.yml", "duration: [20\n")
        self.assertRaisesRegex(ValueError, "exp.yml: invalid YAML: ", recipe.read, path)
