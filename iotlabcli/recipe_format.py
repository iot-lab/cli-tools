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


"""Recipe format of an experiment description, and its API translation.

A recipe names nodes by entries (site/archi/ids, or alias/archi/site) and
associates firmwares, profiles, images, scripts and other associations of
the API to them::

    name: rpl-convergence
    duration: 30
    nodes:
      - alias: 10
        archi: m3:at86rf231
        site: grenoble
    firmwares:
      - file: build/rpl-node.elf
        nodes: [1]

Nodes of an association: the number of an entry of 'nodes' (from 1), or,
in a physical experiment, 'site,archi,ids' or a node address.

`to_api` translates a recipe to the API description (the JSON of
``submit --print-json``), `from_api` translates back.
"""

from __future__ import annotations

from typing import Any

from iotlabcli import helpers
from iotlabcli.parser import common

RECIPE_FIELDS = (
    "name",
    "duration",
    "start",
    "nodes",
    "firmwares",
    "profiles",
    "images",
    "scripts",
    "associations",
)
# Associations of the API written in their own field of a recipe
NODE_KINDS = {"firmware": "firmwares", "profile": "profiles", "image": "images"}
SITE_KINDS = {"script": "scripts", "scriptconfig": "scripts"}
# (recipe field, value field, API field or associations kind)
NODE_FIELDS = (
    ("firmwares", "file", "firmware"),
    ("profiles", "name", "profile"),
    ("images", "image", "image"),
)


def is_recipe(desc: Any) -> bool:
    """A description without 'type' is a recipe, with it the API JSON.

    >>> is_recipe({"duration": 2, "nodes": []}), is_recipe({"type": "alias"})
    (True, False)
    """
    return isinstance(desc, dict) and "type" not in desc


API_ONLY_FIELDS = (
    "reservation",
    "firmwareassociations",
    "profileassociations",
    "siteassociations",
    "mobilities",
)
RECIPE_ONLY_FIELDS = ("start", "firmwares", "images", "scripts")


def _api_entry(entry: Any) -> bool:
    """A node of the API description: an address or an alias selection."""
    return isinstance(entry, str) or (
        isinstance(entry, dict) and ("nbnodes" in entry or "properties" in entry)
    )


def _recipe_entry(entry: Any) -> bool:
    """A node entry of a recipe: archi and ids are in 'properties' in the API."""
    return isinstance(entry, dict) and ("ids" in entry or "archi" in entry)


def _nodes_entries(desc: dict[str, Any]) -> list[Any]:
    nodes = desc.get("nodes")
    return nodes if isinstance(nodes, list) else []


def format_errors(desc: Any) -> list[str]:
    """A recipe with fields of the API description, or the reverse.

    >>> format_errors({"duration": 2, "reservation": None, "nodes": []})
    ['(top level): missing field type (API description?)']
    >>> format_errors({"type": "alias", "firmwares": []})
    ['type: type is a field of the API description, not of a recipe']
    """
    if not isinstance(desc, dict):
        return []
    if is_recipe(desc) and _looks_like_api(desc):
        return ["(top level): missing field type (API description?)"]
    if not is_recipe(desc) and _looks_like_recipe(desc):
        return ["type: type is a field of the API description, not of a recipe"]
    return []


def _looks_like_api(desc: dict[str, Any]) -> bool:
    fields = any(field in desc for field in API_ONLY_FIELDS)
    return fields or any(_api_entry(entry) for entry in _nodes_entries(desc))


def _looks_like_recipe(desc: dict[str, Any]) -> bool:
    fields = any(field in desc for field in RECIPE_ONLY_FIELDS)
    return fields or any(_recipe_entry(entry) for entry in _nodes_entries(desc))


# # # # # # # # # # # # # #
# Nodes                   #
# # # # # # # # # # # # # #


def is_alias(recipe: dict[str, Any]) -> bool:
    """Whether the recipe selects alias nodes (first entry)."""
    return "alias" in recipe["nodes"][0]


def entry_nodes(index: int, entry: dict[str, Any]) -> list[str]:
    """Nodes of the entry `index` (from 0): addresses, or its alias number.

    >>> entry_nodes(0, {"site": "lille", "archi": "m3", "ids": "1-2"})
    ['m3-1.lille.iot-lab.info', 'm3-2.lille.iot-lab.info']
    >>> entry_nodes(2, {"alias": 5, "archi": "m3:at86rf231", "site": "lille"})
    ['3']
    """
    if "alias" in entry:
        return [str(index + 1)]
    return common.nodes_list_from_info(entry["site"], entry["archi"], str(entry["ids"]))


def ref_nodes(ref: int | str, entries: list[list[str]]) -> list[str]:
    """Nodes of a reference of an association.

    >>> ref_nodes(2, [["a"], ["b", "c"]])
    ['b', 'c']
    >>> ref_nodes("lille,m3,1+3", [])
    ['m3-1.lille.iot-lab.info', 'm3-3.lille.iot-lab.info']
    >>> ref_nodes("m3-9.lille.iot-lab.info", [])
    ['m3-9.lille.iot-lab.info']
    """
    if isinstance(ref, int):
        return entries[ref - 1]
    if "," in ref:
        parts = [part.strip() for part in ref.split(",")]
        if len(parts) != 3:
            raise ValueError(f"{ref!r} is not site,archi,ids")
        return common.nodes_list_from_info(*parts)
    return [ref]


def refs_nodes(refs: list[int | str], entries: list[list[str]]) -> list[str]:
    """Nodes of the references of an association."""
    return [node for ref in refs for node in ref_nodes(ref, entries)]


def _api_nodes(recipe: dict[str, Any]) -> list[Any]:
    if is_alias(recipe):
        return [_alias_nodes(i, entry) for i, entry in enumerate(recipe["nodes"])]
    nodes = set()
    for index, entry in enumerate(recipe["nodes"]):
        nodes.update(entry_nodes(index, entry))
    return sorted(nodes, key=helpers.node_url_sort_key)


def _alias_nodes(index: int, entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "alias": str(index + 1),
        "nbnodes": entry["alias"],
        "properties": {
            "archi": entry["archi"],
            "site": entry["site"],
            "mobile": entry.get("mobile", False),
        },
    }


# # # # # # # # # # # # # #
# Recipe to API           #
# # # # # # # # # # # # # #


def _merged(pairs: list[tuple[str, list[str]]], key: str, resource: str) -> Any:
    """[{<key>: name, <resource>: values}] merged by name, None if empty."""
    merged: dict[str, list[str]] = {}
    for name, values in pairs:
        known = merged.setdefault(name, [])
        known.extend(value for value in values if value not in known)
    if not merged:
        return None
    return [{key: name, resource: values} for name, values in merged.items()]


def _node_pairs(
    recipe: dict[str, Any], field: str, value: str, entries: list[list[str]]
) -> list[tuple[str, list[str]]]:
    return [
        (assoc[value], refs_nodes(assoc["nodes"], entries))
        for assoc in recipe.get(field) or []
    ]


def _other_pairs(
    recipe: dict[str, Any], resource: str, entries: list[list[str]]
) -> dict[str, list[tuple[str, list[str]]]]:
    """Pairs of the generic associations of `resource` (nodes or sites), by kind."""
    pairs: dict[str, list[tuple[str, list[str]]]] = {}
    for assoc in recipe.get("associations") or []:
        if resource in assoc:
            values = assoc[resource]
            if resource == "nodes":
                values = refs_nodes(values, entries)
            pairs.setdefault(assoc["kind"], []).append((assoc["value"], values))
    return pairs


def _api_node_associations(recipe: dict[str, Any], entries: list) -> Any:
    pairs = _other_pairs(recipe, "nodes", entries)
    images = _node_pairs(recipe, "images", "image", entries)
    if images:
        pairs["image"] = images
    return _by_kind(pairs, "nodes")


def _api_site_associations(recipe: dict[str, Any]) -> Any:
    pairs = _other_pairs(recipe, "sites", [])
    for script in recipe.get("scripts") or []:
        pairs.setdefault("script", []).append((script["file"], script["sites"]))
        if "config" in script:
            config = (script["config"], script["sites"])
            pairs.setdefault("scriptconfig", []).append(config)
    return _by_kind(pairs, "sites")


def _by_kind(pairs: dict[str, list], resource: str) -> Any:
    assocs = {
        kind: _merged(kind_pairs, f"{kind}name", resource)
        for kind, kind_pairs in pairs.items()
    }
    return assocs or None


def to_api(recipe: dict[str, Any]) -> dict[str, Any]:
    """Translate a checked recipe to the API description."""
    entries = [entry_nodes(i, entry) for i, entry in enumerate(recipe["nodes"])]
    firmwares = _node_pairs(recipe, "firmwares", "file", entries)
    profiles = _node_pairs(recipe, "profiles", "name", entries)
    return {
        "name": recipe.get("name"),
        "duration": recipe["duration"],
        "reservation": recipe.get("start"),
        "type": "alias" if is_alias(recipe) else "physical",
        "nodes": _api_nodes(recipe),
        "firmwareassociations": _merged(firmwares, "firmwarename", "nodes"),
        "profileassociations": _merged(profiles, "profilename", "nodes"),
        "associations": _api_node_associations(recipe, entries),
        "siteassociations": _api_site_associations(recipe),
        "profiles": None,
        "mobilities": None,
    }


# # # # # # # # # # # # # #
# API to recipe           #
# # # # # # # # # # # # # #


def ids_str(ids: list[int]) -> int | str:
    """Short form of node numbers.

    >>> ids_str([1, 2, 3, 5, 7, 8]), ids_str([4])
    ('1-3+5+7-8', 4)
    """
    if len(ids) == 1:
        return ids[0]
    ranges: list[list[int]] = []
    for num in sorted(ids):
        if ranges and num == ranges[-1][-1] + 1:
            ranges[-1].append(num)
        else:
            ranges.append([num])
    return "+".join(_range_str(r) for r in ranges)


def _range_str(nums: list[int]) -> str:
    return str(nums[0]) if len(nums) == 1 else f"{nums[0]}-{nums[-1]}"


def _api_node_lists(api: dict[str, Any]) -> list[tuple[str, str, list]]:
    """(recipe field, value field, API association list) of the API nodes
    associations: firmwares, profiles, images and 'associations:<kind>'."""
    assocs = api.get("associations") or {}
    lists = [
        ("firmwares", "file", api.get("firmwareassociations") or []),
        ("profiles", "name", api.get("profileassociations") or []),
        ("images", "image", assocs.get("image") or []),
    ]
    for kind, assoclist in assocs.items():
        if kind != "image":
            lists.append((f"associations:{kind}", "value", assoclist or []))
    return lists


def _names(assoclist: list[dict[str, Any]]) -> list[tuple[str, list[str]]]:
    """(name, nodes or sites) of an API association list."""
    pairs = []
    for assoc in assoclist:
        name_key = next(k for k in assoc if k not in ("nodes", "sites"))
        pairs.append((assoc[name_key], assoc.get("nodes", assoc.get("sites", []))))
    return pairs


def _signatures(api: dict[str, Any]) -> dict[str, tuple]:
    """Associations of each node: nodes with the same ones share an entry."""
    lists = _api_node_lists(api)
    signature: dict[str, list] = {}
    for index, (_, _, assoclist) in enumerate(lists):
        for name, nodes in _names(assoclist):
            for node in nodes:
                signature.setdefault(str(node), [None] * len(lists))[index] = name
    return {node: tuple(sig) for node, sig in signature.items()}


def _physical_entries(api: dict[str, Any]) -> tuple[list[dict], dict[str, int]]:
    """Recipe entries of physical nodes, and the entry (from 1) of each node."""
    signatures = _signatures(api)
    groups: dict[tuple, list[str]] = {}
    for node in sorted(api["nodes"], key=helpers.node_url_sort_key):
        site_archi = helpers.node_url_sort_key(node)[:2]
        groups.setdefault((site_archi, signatures.get(node)), []).append(node)
    entries, entry_of = [], {}
    for index, ((site_archi, _), nodes) in enumerate(groups.items()):
        nums = [helpers.node_url_sort_key(node)[2] for node in nodes]
        site, archi = site_archi
        entries.append({"site": site, "archi": archi, "ids": ids_str(nums)})
        entry_of.update({node: index + 1 for node in nodes})
    return entries, entry_of


def _alias_entries(api: dict[str, Any]) -> tuple[list[dict], dict[str, int]]:
    entries, entry_of = [], {}
    for index, node in enumerate(api["nodes"]):
        props = node["properties"]
        entry = {"alias": node["nbnodes"], "archi": props["archi"]}
        entry["site"] = props["site"]
        if props.get("mobile"):
            entry["mobile"] = True
        entries.append(entry)
        entry_of[str(node["alias"])] = index + 1
    return entries, entry_of


def _entry_refs(nodes: list, entry_of: dict[str, int]) -> list[int]:
    refs: list[int] = []
    for node in nodes:
        ref = entry_of[str(node)]
        if ref not in refs:
            refs.append(ref)
    return refs


def _recipe_node_assocs(recipe: dict, api: dict, entry_of: dict[str, int]) -> None:
    for field, value_key, assoclist in _api_node_lists(api):
        field, _, kind = field.partition(":")
        head = {"kind": kind} if kind else {}
        for name, nodes in _names(assoclist):
            assoc = {**head, value_key: name, "nodes": _entry_refs(nodes, entry_of)}
            recipe.setdefault(field, []).append(assoc)


def _recipe_scripts(recipe: dict, api: dict) -> None:
    siteassocs = api.get("siteassociations") or {}
    configs = {
        site: name
        for name, sites in _names(siteassocs.get("scriptconfig") or [])
        for site in sites
    }
    groups: dict[tuple, list[str]] = {}
    for name, sites in _names(siteassocs.get("script") or []):
        for site in sites:
            groups.setdefault((name, configs.get(site)), []).append(site)
    for (name, config), sites in groups.items():
        script = {"file": name, "config": config, "sites": sites}
        recipe.setdefault("scripts", []).append(
            {k: v for k, v in script.items() if v is not None}
        )


def _recipe_site_assocs(recipe: dict, api: dict) -> None:
    for kind, assoclist in (api.get("siteassociations") or {}).items():
        if kind in SITE_KINDS:
            continue
        for name, sites in _names(assoclist or []):
            assoc = {"kind": kind, "value": name, "sites": sites}
            recipe.setdefault("associations", []).append(assoc)


def from_api(api: dict[str, Any]) -> dict[str, Any]:
    """Translate an API description to a recipe."""
    alias = api["type"] == "alias"
    entries, entry_of = (_alias_entries if alias else _physical_entries)(api)
    recipe: dict[str, Any] = {"name": api.get("name"), "duration": api["duration"]}
    recipe["start"] = api.get("reservation")
    recipe = {key: value for key, value in recipe.items() if value is not None}
    recipe["nodes"] = entries
    _recipe_node_assocs(recipe, api, entry_of)
    _recipe_scripts(recipe, api)
    _recipe_site_assocs(recipe, api)
    return {key: recipe[key] for key in RECIPE_FIELDS if key in recipe}


# # # # # # # # # # # # # # # # # # # # #
# Checks the recipe schema cannot do    #
# # # # # # # # # # # # # # # # # # # # #


def _entries_errors(recipe: dict[str, Any]) -> list[str]:
    """Physical and alias entries not mixed, valid ids, nodes given once."""
    alias = is_alias(recipe)
    errors, seen = [], {}
    for index, entry in enumerate(recipe["nodes"]):
        if ("alias" in entry) != alias:
            errors.append(f"nodes[{index}]: alias and site/archi/ids entries mixed")
            continue
        errors += _entry_errors(index, entry, seen)
    return errors


def _entry_errors(index: int, entry: dict, seen: dict[str, int]) -> list[str]:
    try:
        nodes = entry_nodes(index, entry)
    except ValueError as err:
        return [f"nodes[{index}].ids: {err}"]
    errors = [
        f"nodes[{index}]: {node} is already in nodes[{seen[node]}]"
        for node in nodes
        if node in seen
    ]
    seen.update({node: index for node in nodes if node not in seen})
    return errors


def _ref_errors(where: str, ref: int | str, recipe: dict, entries: list) -> list[str]:
    if isinstance(ref, int):
        if ref > len(entries):
            return [f"{where}: no entry {ref} in nodes (1 to {len(entries)})"]
        return []
    if is_alias(recipe):
        return [f"{where}: {ref!r}, an alias experiment names entries by number"]
    return _physical_ref_errors(where, ref, entries)


def _physical_ref_errors(where: str, ref: str, entries: list) -> list[str]:
    try:
        nodes = ref_nodes(ref, entries)
    except ValueError as err:
        return [f"{where}: {err}"]
    known = {node for entry in entries for node in entry}
    missing = [node for node in nodes if node not in known]
    if missing:
        return [f"{where}: {', '.join(missing)} not in the nodes of the experiment"]
    return []


def _node_assoc_lists(recipe: dict[str, Any]) -> list[tuple[str, list]]:
    """(path, associations) of each kind of nodes association."""
    lists = [(field, recipe.get(field) or []) for field, _, _ in NODE_FIELDS]
    kinds: dict[str, list] = {}
    for index, assoc in enumerate(recipe.get("associations") or []):
        if "nodes" in assoc:
            kinds.setdefault(assoc["kind"], []).append((index, assoc))
    for kind, indexed in kinds.items():
        lists.append((f"associations:{kind}", indexed))
    return lists


def _assoc_list_errors(path: str, assocs: list, recipe: dict, entries: list) -> list:
    """References of an association kind valid, each node associated once."""
    errors: list[str] = []
    owner: dict[str, str] = {}
    for position, assoc in enumerate(assocs):
        index, assoc = assoc if isinstance(assoc, tuple) else (position, assoc)
        where = f"{path.split(':')[0]}[{index}]"
        for num, ref in enumerate(assoc["nodes"]):
            ref_where = f"{where}.nodes[{num}]"
            errors += _ref_errors(ref_where, ref, recipe, entries) or _owner_errors(
                ref_where, where, ref, entries, owner
            )
    return errors


def _owner_errors(where: str, assoc: str, ref: Any, entries: list, owner: dict) -> list:
    errors = []
    for node in ref_nodes(ref, entries):
        if node in owner:
            again = (
                "given twice in" if owner[node] == assoc else "already associated in"
            )
            errors.append(f"{where}: {node} is {again} {owner[node]}")
        owner.setdefault(node, assoc)
    return errors


def _associations_errors(recipe: dict[str, Any]) -> list[str]:
    """Generic associations: nodes or sites, not a kind with its own field."""
    errors = []
    for index, assoc in enumerate(recipe.get("associations") or []):
        errors += _association_errors(f"associations[{index}]", assoc)
    return errors


def _association_errors(where: str, assoc: dict[str, Any]) -> list[str]:
    if ("nodes" in assoc) == ("sites" in assoc):
        return [f"{where}: needs nodes or sites, one of them"]
    own = NODE_KINDS if "nodes" in assoc else SITE_KINDS
    if assoc["kind"] in own:
        return [f"{where}.kind: use the field {own[assoc['kind']]}"]
    return []


def _scripts_errors(recipe: dict[str, Any]) -> list[str]:
    """One script per site, compared on their first label as the server does."""
    errors, seen = [], {}
    for index, script in enumerate(recipe.get("scripts") or []):
        for site in (site.split(".")[0] for site in script["sites"]):
            if site in seen:
                errors.append(
                    f"scripts[{index}].sites: {site!r} already has a script "
                    f"in scripts[{seen[site]}]"
                )
            seen.setdefault(site, index)
    return errors


def recipe_errors(recipe: dict[str, Any]) -> list[str]:
    """Errors of a recipe valid for its schema, [] if none."""
    found = _entries_errors(recipe)
    if found:
        return found
    found = _associations_errors(recipe) + _scripts_errors(recipe)
    entries = [entry_nodes(i, entry) for i, entry in enumerate(recipe["nodes"])]
    for path, assocs in _node_assoc_lists(recipe):
        found += _assoc_list_errors(path, assocs, recipe, entries)
    return found


def file_references(recipe: dict[str, Any]) -> list[tuple[str, str]]:
    """(field path, file) of the firmwares, scripts and script configurations."""
    refs = [
        (f"firmwares[{index}].file", firmware["file"])
        for index, firmware in enumerate(recipe.get("firmwares") or [])
    ]
    for index, script in enumerate(recipe.get("scripts") or []):
        refs.append((f"scripts[{index}].file", script["file"]))
        if "config" in script:
            refs.append((f"scripts[{index}].config", script["config"]))
    return refs


def set_paths(recipe: dict[str, Any], files: dict[str, str]) -> None:
    """Replace the file names of `recipe` by their path in `files`, if any.

    >>> recipe = {"firmwares": [{"file": "a.elf"}], "scripts": [{"file": "s"}]}
    >>> set_paths(recipe, {"a.elf": "build/a.elf"})
    >>> recipe
    {'firmwares': [{'file': 'build/a.elf'}], 'scripts': [{'file': 's'}]}
    """
    for firmware in recipe.get("firmwares") or []:
        firmware["file"] = files.get(firmware["file"], firmware["file"])
    for script in recipe.get("scripts") or []:
        for key in set(script) & {"file", "config"}:
            script[key] = files.get(script[key], script[key])
