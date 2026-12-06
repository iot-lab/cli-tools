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


"""Experiment recipes: an experiment described in a file, JSON or YAML.

Two formats: the recipe format (see recipe_format.py, schema
``iotlabcli/schemas/experiment-recipe.schema.json``), or the description
sent to the REST API (``iotlab-experiment submit --print-json``, schema
``iotlabcli/schemas/experiment.schema.json``), told apart by the 'type'
field of the API description. Both are checked by a small checker that walks
the schema (no ``jsonschema`` dependency), then by checks the schema cannot
express (nodes of the associations, field names).

Firmware and script names of a recipe are paths relative to the recipe file.
"""

from __future__ import annotations

import functools
import json
import os
import re
from collections.abc import Callable, Sequence
from importlib import resources
from typing import Any

import yaml

from iotlabcli import helpers, recipe_format

SCHEMA_FILE = "experiment.schema.json"
RECIPE_SCHEMA_FILE = "experiment-recipe.schema.json"
YAML_EXTENSIONS = (".yaml", ".yml")

# Keywords of the schema that do not check anything
ANNOTATIONS = ("$schema", "$id", "$defs", "title", "description", "x-error")

# Files of a description: association list, name field, nodes or sites field
FILE_ASSOCIATIONS = (
    (("firmwareassociations",), "firmwarename", "nodes"),
    (("siteassociations", "script"), "scriptname", "sites"),
    (("siteassociations", "scriptconfig"), "scriptconfigname", "sites"),
)
FILE_NAME_RE = re.compile(r"^[0-9A-Za-z_-]+(\.[0-9A-Za-z_-]+)?$")

_JSON_TYPES: dict[str, Any] = {
    "object": dict,
    "array": list,
    "string": str,
    "integer": int,
    "number": (int, float),
    "boolean": bool,
    "null": type(None),
}
_PY_TYPES = {
    dict: "object",
    list: "array",
    str: "string",
    int: "integer",
    float: "number",
    bool: "boolean",
    type(None): "null",
}


# # # # # # # # # # # # # #
# Reading and writing     #
# # # # # # # # # # # # # #


def is_yaml(path: str) -> bool:
    """Return whether `path` names a YAML recipe.

    >>> is_yaml("recipe.yml"), is_yaml("dir/recipe.YAML"), is_yaml("exp.json")
    (True, True, False)
    """
    return os.path.splitext(path)[1].lower() in YAML_EXTENSIONS


def _parse_yaml(text: str, path: str) -> Any:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as err:
        raise ValueError(f"{path}: invalid YAML: {err}")


def _parse_json(text: str, path: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as err:
        raise ValueError(f"{path}: invalid JSON: {err}")


def read(path: str) -> dict[str, Any]:
    """Read the experiment description of `path`, JSON or YAML by extension."""
    parse = _parse_yaml if is_yaml(path) else _parse_json
    desc = parse(str(helpers.read_file(path)), path)
    if not isinstance(desc, dict):
        raise ValueError(f"{path}: the description must be a mapping of fields")
    return desc


def yaml_dumps(obj: Any, files: dict[str, str] | None = None) -> str:
    """Dump `obj`, an experiment or its API description, as a YAML recipe.

    `files` gives the path of each file name of `obj`.
    """
    api = json.loads(helpers.json_dumps(obj))
    recipe = recipe_format.from_api(api)
    recipe_format.set_paths(recipe, files or {})
    text = yaml.dump(recipe, Dumper=_RecipeDumper, sort_keys=False)
    return text.rstrip("\n")


class _RecipeDumper(yaml.SafeDumper):  # pylint: disable=too-many-ancestors
    """Block style, except lists of scalars: nodes: [1, 2]."""

    def represent_list(self, data):
        flow = all(isinstance(item, (int, str)) for item in data)
        return self.represent_sequence("tag:yaml.org,2002:seq", data, flow_style=flow)


_RecipeDumper.add_representer(list, _RecipeDumper.represent_list)


# # # # # # # # # # # # # #
# Schema checker          #
# # # # # # # # # # # # # #


@functools.lru_cache(maxsize=2)
def load_schema(name: str = SCHEMA_FILE) -> dict[str, Any]:
    """Return the JSON schema `name`, of the API description by default."""
    text = resources.files("iotlabcli").joinpath("schemas", name).read_text()
    return json.loads(text)


def _child(path: str, key: str | int) -> str:
    """Path of a field or of an item.

    >>> _child("", "nodes"), _child("nodes", 2), _child("nodes[2]", "alias")
    ('nodes', 'nodes[2]', 'nodes[2].alias')
    """
    if isinstance(key, int):
        return f"{path}[{key}]"
    return f"{path}.{key}" if path else key


def _type_name(value: Any) -> str:
    return _PY_TYPES.get(type(value), type(value).__name__)


def _show(value: Any) -> str:
    text = repr(value)
    return text if len(text) <= 40 else text[:37] + "..."


def _is_type(value: Any, name: str) -> bool:
    """Type check of JSON schema, a boolean is not a number.

    >>> _is_type(True, "integer"), _is_type(1, "integer"), _is_type(None, "null")
    (False, True, True)
    """
    if isinstance(value, bool) and name in ("integer", "number"):
        return False
    return isinstance(value, _JSON_TYPES[name])


class SchemaChecker:
    """Check a value against a subset of JSON schema (draft 2020-12).

    Keywords: type, const, enum, pattern, minLength, minimum, minItems,
    required, properties, additionalProperties, items, if/then/else and
    local $ref. 'x-error' gives the message of a pattern mismatch.
    """

    def __init__(self, root: dict[str, Any]) -> None:
        self.root = root
        self._checks: dict[str, Callable[..., None]] = {
            "type": self._noop,  # checked first, in _check
            "$ref": self._noop,  # resolved in _check
            "const": self._const,
            "enum": self._enum,
            "pattern": self._pattern,
            "minLength": self._min_length,
            "minimum": self._minimum,
            "minItems": self._min_items,
            "required": self._required,
            "properties": self._properties,
            "additionalProperties": self._additional,
            "items": self._items,
            "if": self._if,
            "then": self._noop,  # with 'if'
            "else": self._noop,  # with 'if'
        }

    def errors(self, value: Any) -> list[str]:
        """Return the errors of `value`: 'field.path: problem'."""
        errors: list[str] = []
        self._check(value, self.root, "", errors)
        return errors

    def unsupported(self, node: Any = None) -> set[str]:
        """Return the keywords of the schema this checker does not know."""
        node = self.root if node is None else node
        if isinstance(node, list):
            return set().union(*(self.unsupported(n) for n in node))
        if not isinstance(node, dict):
            return set()
        return self._unsupported_keys(node)

    def _unsupported_keys(self, node: dict[str, Any]) -> set[str]:
        keys = set(node) - set(self._checks) - set(ANNOTATIONS)
        for key in ("properties", "$defs"):
            keys |= self.unsupported(list(node.get(key, {}).values()))
        others = [v for k, v in node.items() if k not in ("properties", "$defs")]
        return keys | self.unsupported(others)

    def _resolve(self, schema: dict[str, Any]) -> dict[str, Any]:
        """Follow a local '$ref': '#/$defs/name'."""
        while "$ref" in schema:
            node: Any = self.root
            for part in schema["$ref"].lstrip("#/").split("/"):
                node = node[part]
            schema = node
        return schema

    def _check(self, value: Any, schema: dict, path: str, errors: list) -> None:
        schema = self._resolve(schema)
        if not self._type(value, schema, path, errors):
            return
        for keyword in schema:
            keyword_check = self._checks.get(keyword, self._noop)
            keyword_check(value, schema, path, errors)

    @staticmethod
    def _where(path: str) -> str:
        return path or "(top level)"

    def _type(self, value: Any, schema: dict, path: str, errors: list) -> bool:
        types = schema.get("type")
        if types is None:
            return True
        types = [types] if isinstance(types, str) else types
        if any(_is_type(value, name) for name in types):
            return True
        errors.append(
            f"{self._where(path)}: expected {' or '.join(types)}, "
            f"got {_type_name(value)} {_show(value)}"
        )
        return False

    def _noop(self, *_: Any) -> None:
        """Keyword checked elsewhere."""

    def _const(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if value != schema["const"]:
            errors.append(f"{self._where(path)}: must be {schema['const']!r}")

    def _enum(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if value not in schema["enum"]:
            allowed = ", ".join(str(v) for v in schema["enum"])
            errors.append(
                f"{self._where(path)}: {_show(value)} is not one of {allowed}"
            )

    def _pattern(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if not isinstance(value, str) or re.search(schema["pattern"], value):
            return
        expected = schema.get("x-error", f"does not match {schema['pattern']}")
        errors.append(f"{self._where(path)}: {_show(value)} is invalid, {expected}")

    def _min_length(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if isinstance(value, str) and len(value) < schema["minLength"]:
            errors.append(f"{self._where(path)}: must not be empty")

    def _minimum(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if _is_type(value, "number") and value < schema["minimum"]:
            errors.append(
                f"{self._where(path)}: must be >= {schema['minimum']}, got {value}"
            )

    def _min_items(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if isinstance(value, list) and len(value) < schema["minItems"]:
            errors.append(
                f"{self._where(path)}: needs at least {schema['minItems']} item(s)"
            )

    def _required(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if not isinstance(value, dict):
            return
        for key in schema["required"]:
            if key not in value:
                errors.append(f"{_child(path, key)}: missing required field")

    def _properties(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if not isinstance(value, dict):
            return
        for key, subschema in schema["properties"].items():
            if key in value:
                self._check(value[key], subschema, _child(path, key), errors)

    def _additional(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if not isinstance(value, dict):
            return
        known = schema.get("properties", {})
        extra = [key for key in value if key not in known]
        additional = schema["additionalProperties"]
        if additional is False:
            self._unknown_fields(extra, known, path, errors)
            return
        for key in extra:
            self._check(value[key], additional, _child(path, key), errors)

    @staticmethod
    def _unknown_fields(extra: list, known: dict, path: str, errors: list) -> None:
        allowed = ", ".join(known)
        for key in extra:
            errors.append(f"{_child(path, key)}: unknown field (allowed: {allowed})")

    def _items(self, value: Any, schema: dict, path: str, errors: list) -> None:
        if not isinstance(value, list):
            return
        for index, item in enumerate(value):
            self._check(item, schema["items"], _child(path, index), errors)

    def _if(self, value: Any, schema: dict, path: str, errors: list) -> None:
        matches = not self._sub_errors(value, schema["if"], path)
        branch = schema.get("then" if matches else "else")
        if branch is not None:
            self._check(value, branch, path, errors)

    def _sub_errors(self, value: Any, schema: dict, path: str) -> list[str]:
        errors: list[str] = []
        self._check(value, schema, path, errors)
        return errors


# # # # # # # # # # # # # # # # # # # # # # #
# Checks that the schema cannot express     #
# # # # # # # # # # # # # # # # # # # # # # #


def _experiment_nodes(desc: dict[str, Any]) -> set[str]:
    if desc["type"] == "alias":
        return {str(node["alias"]) for node in desc["nodes"]}
    return {str(node) for node in desc["nodes"]}


def _duplicated_nodes(desc: dict[str, Any]) -> list[str]:
    errors = []
    seen: set[str] = set()
    for index, node in enumerate(desc["nodes"]):
        key = str(node["alias"]) if desc["type"] == "alias" else str(node)
        if key in seen:
            errors.append(f"nodes[{index}]: {key!r} is given twice")
        seen.add(key)
    return errors


def _node_associations(desc: dict[str, Any]) -> list[tuple[str, list]]:
    """(path, list of associations) of the nodes associations."""
    assocs = [
        ("firmwareassociations", desc.get("firmwareassociations") or []),
        ("profileassociations", desc.get("profileassociations") or []),
    ]
    for kind, assoclist in (desc.get("associations") or {}).items():
        assocs.append((f"associations.{kind}", assoclist))
    return assocs


def _association_nodes(path: str, assoclist: list, nodes: set[str]) -> list[str]:
    """Nodes of an association kind: in the experiment, one value per node."""
    errors = []
    owner: dict[str, str] = {}
    for index, assoc in enumerate(assoclist):
        for num, node in enumerate(assoc["nodes"]):
            where = f"{path}[{index}].nodes[{num}]"
            errors += _association_node(where, str(node), nodes, owner)
            owner.setdefault(str(node), f"{path}[{index}]")
    return errors


def _association_node(where: str, node: str, nodes: set, owner: dict) -> list[str]:
    if node not in nodes:
        return [f"{where}: {node!r} is not a node of the experiment"]
    if node in owner:
        return [f"{where}: {node!r} is already associated in {owner[node]}"]
    return []


def _named_fields(desc: dict[str, Any]) -> list[str]:
    """{<kind>name: ..., nodes|sites: [...]} of associations and siteassociations"""
    errors = []
    for field, resource in (("associations", "nodes"), ("siteassociations", "sites")):
        for kind, assoclist in (desc.get(field) or {}).items():
            errors += _named_field(f"{field}.{kind}", kind, resource, assoclist)
    return errors


def _named_field(path: str, kind: str, resource: str, assoclist: list) -> list[str]:
    expected = {f"{kind}name", resource}
    errors = []
    for index, assoc in enumerate(assoclist):
        if set(assoc) != expected:
            fields = ", ".join(sorted(assoc))
            errors.append(
                f"{path}[{index}]: expected the fields {kind}name and {resource}, "
                f"got {fields}"
            )
    return errors


def _script_sites(desc: dict[str, Any]) -> list[str]:
    """One script per site, a scriptconfig only with a script."""
    siteassocs = desc.get("siteassociations") or {}
    sites: dict[str, set[str]] = {}
    errors = []
    for kind in ("script", "scriptconfig"):
        sites[kind] = set()
        for index, assoc in enumerate(siteassocs.get(kind) or []):
            path = f"siteassociations.{kind}[{index}]"
            errors += _script_site(path, assoc.get("sites", []), sites[kind])
    for site in sorted(sites["scriptconfig"] - sites["script"]):
        errors.append(f"siteassociations.scriptconfig: {site!r} has no script")
    return errors


def _script_site(path: str, sites: list, seen: set[str]) -> list[str]:
    """Sites compared on their first label, as the server does."""
    errors = []
    for site in (site_name(site) for site in sites):
        if site in seen:
            errors.append(f"{path}.sites: only one per site, {site!r} given twice")
        seen.add(site)
    return errors


def site_name(site: str) -> str:
    """Site of a site or of its frontend address.

    >>> site_name("grenoble"), site_name("grenoble.iot-lab.info")
    ('grenoble', 'grenoble')
    """
    return site.split(".")[0]


def _file_names(desc: dict[str, Any]) -> list[str]:
    """File names of the description must be valid once their path is removed."""
    errors = []
    for path, name in file_references(desc):
        if not isinstance(name, str) or not FILE_NAME_RE.match(os.path.basename(name)):
            errors.append(
                f"{path}: {_show(name)} is invalid, a file name of letters, digits, "
                "'_' and '-' with one extension at most"
            )
    return errors


def _consistency_errors(desc: dict[str, Any]) -> list[str]:
    errors = _duplicated_nodes(desc) + _named_fields(desc)
    if errors:
        return errors
    nodes = _experiment_nodes(desc)
    for path, assoclist in _node_associations(desc):
        errors += _association_nodes(path, assoclist, nodes)
    return errors + _script_sites(desc) + _file_names(desc)


def validate_api(desc: Any) -> list[str]:
    """Return the errors of the API description `desc`, [] if valid."""
    errors = SchemaChecker(load_schema()).errors(desc)
    if errors:
        return errors
    return _consistency_errors(desc)


def validate_recipe(desc: dict[str, Any]) -> list[str]:
    """Return the errors of the recipe `desc`, [] if valid.

    The API description it translates to is checked too.
    """
    errors = SchemaChecker(load_schema(RECIPE_SCHEMA_FILE)).errors(desc)
    errors = errors or recipe_format.recipe_errors(desc)
    if errors:
        return errors
    api_errors = validate_api(recipe_format.to_api(desc))
    return [f"(API description) {error}" for error in api_errors]


def validate(desc: Any) -> list[str]:
    """Return the errors of a recipe or an API description, [] if valid."""
    errors = recipe_format.format_errors(desc)
    if errors:
        return errors
    if recipe_format.is_recipe(desc):
        return validate_recipe(desc)
    return validate_api(desc)


def errors_message(path: str, errors: Sequence[str]) -> str:
    """Message of the errors of the recipe `path`."""
    lines = "\n".join(f"  {error}" for error in errors)
    return f"{path}: invalid experiment description:\n{lines}"


def raise_on_errors(path: str, errors: Sequence[str]) -> None:
    """Raise a ValueError listing `errors`, if any."""
    if errors:
        raise ValueError(errors_message(path, errors))


# # # # # # # # # # # # # #
# Files of a recipe       #
# # # # # # # # # # # # # #


def _file_associations(desc: dict[str, Any]) -> list[tuple[str, list, str, str]]:
    """(path, list, name field, resource field) of the file associations."""
    found = []
    for keys, name_field, resource in FILE_ASSOCIATIONS:
        node: Any = desc
        for key in keys:
            node = (node or {}).get(key)
        found.append((".".join(keys), node or [], name_field, resource))
    return found


def file_references(desc: dict[str, Any]) -> list[tuple[str, Any]]:
    """(field path, name) of the firmwares, scripts and script configurations."""
    refs = []
    for path, assoclist, name_field, _ in _file_associations(desc):
        for index, assoc in enumerate(assoclist):
            refs.append((f"{path}[{index}].{name_field}", assoc.get(name_field)))
    return refs


def resolve_files(
    names: Sequence[str], recipe_path: str, files_list: Sequence[str] = ()
) -> dict[str, str]:
    """Return {name: path} of the files of a recipe.

    A path of `files_list` (-l) replaces the name with the same basename.
    The others are relative to the directory of the recipe: the current
    directory when the recipe is in it, as before.

    >>> resolve_files(['a', 'b', 'c', 'a'], 'exp.json', ['dir/c', 'dir/a'])
    {'a': 'dir/a', 'b': 'b', 'c': 'dir/c'}

    >>> resolve_files(['build/a.elf', 'b.sh'], 'recipes/exp.yml')
    {'b.sh': 'recipes/b.sh', 'build/a.elf': 'recipes/build/a.elf'}

    >>> resolve_files(['build/a.elf'], 'recipes/exp.yml', ['out/a.elf'])
    {'build/a.elf': 'out/a.elf'}

    >>> resolve_files(['a', 'b'], 'exp.json', ['dir/a', 'dir/c'])
    Traceback (most recent call last):
    ...
    ValueError: Filespath ['dir/c'] not in files list ['a', 'b']
    """
    given = {os.path.basename(path): path for path in files_list}
    _check_given_basenames(given, names)
    recipe_dir = os.path.dirname(recipe_path)
    files = {}
    for name in sorted(set(names)):
        default = os.path.join(recipe_dir, os.path.expanduser(name))
        files[name] = given.pop(os.path.basename(name), default)
    if given:
        raise ValueError(
            f"Filespath {list(given.values())} not in files list {sorted(set(names))}"
        )
    return files


def _check_given_basenames(given: dict[str, str], names: Sequence[str]) -> None:
    """A path of -l must match one file of the recipe only.

    >>> _check_given_basenames({"a.elf": "out/a.elf"}, ["x/a.elf", "y/a.elf"])
    Traceback (most recent call last):
    ...
    ValueError: -l out/a.elf matches several files of the recipe: x/a.elf, y/a.elf
    """
    for base, path in given.items():
        matches = sorted({name for name in names if os.path.basename(name) == base})
        if len(matches) > 1:
            raise ValueError(
                f"-l {path} matches several files of the recipe: {', '.join(matches)}"
            )


def missing_files(refs: list[tuple[str, Any]], files: dict[str, str]) -> list[str]:
    """Errors of the files `refs` (field path, name) not found at their path
    in `files`."""
    errors = []
    for path, name in refs:
        if not file_exists(files[name]):
            errors.append(f"{path}: file not found: {files[name]}")
    return errors


def file_exists(path: str) -> bool:
    """Whether `path` ('~' expanded) is a file."""
    return os.path.isfile(os.path.expanduser(path))


def rename_files(desc: dict[str, Any], names: dict[str, str]) -> None:
    """Replace the file names of `desc` by their name in the submission.

    Entries that end with the same name are merged.
    """
    for keys, name_field, resource in FILE_ASSOCIATIONS:
        parent: Any = desc
        for key in keys[:-1]:
            parent = parent.get(key) or {}
        assoclist = parent.get(keys[-1])
        if assoclist:
            parent[keys[-1]] = _renamed(assoclist, name_field, resource, names)


def _renamed(assoclist: list, name_field: str, resource: str, names: dict) -> list:
    merged: dict[str, dict[str, Any]] = {}
    for assoc in assoclist:
        name = names[assoc[name_field]]
        entry = merged.setdefault(name, {name_field: name, resource: []})
        entry[resource].extend(assoc[resource])
    return list(merged.values())


def normalize(desc: dict[str, Any]) -> None:
    """Aliases and nodes of the associations as strings, as the API sends them.

    A YAML recipe may write 'alias: 1' and 'nodes: [1]'.
    """
    if desc["type"] == "alias":
        for node in desc["nodes"]:
            node["alias"] = str(node["alias"])
    assocs = [assoc for _, assoclist in _node_associations(desc) for assoc in assoclist]
    for assoc in assocs:
        assoc["nodes"] = [str(node) for node in assoc["nodes"]]


def load_files(
    path: str, files_list: Sequence[str] = ()
) -> tuple[dict[str, Any], dict[str, str]]:
    """Read and check the recipe or API description `path` and its files.

    Return the API description and {file name: path} of its files.
    """
    desc = read(path)
    raise_on_errors(path, validate(desc))
    if recipe_format.is_recipe(desc):
        refs = recipe_format.file_references(desc)
        desc = recipe_format.to_api(desc)
    else:
        refs = file_references(desc)
    files = resolve_files([name for _, name in refs], path, files_list)
    raise_on_errors(path, missing_files(refs, files))
    return desc, files


def check(path: str, files_list: Sequence[str] = ()) -> dict[str, Any]:
    """Check the recipe `path` and its files without submitting it."""
    _, files = load_files(path, files_list)
    return {"file": path, "valid": True, "files": files}
