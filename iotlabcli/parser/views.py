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

"""Views of the results of the commands, for a person on a terminal

A view takes the result of a command, most often the answer of the API, and
returns what rich prints. It raises on a result it does not know (KeyError,
TypeError...): common.output_result then prints the JSON.
"""

# pylint: disable=too-many-lines

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

from rich import box
from rich.console import Console, ConsoleOptions, Group, RenderableType
from rich.measure import Measurement
from rich.progress_bar import ProgressBar
from rich.segment import Segment
from rich.table import Table
from rich.text import Text

from iotlabcli import helpers
from iotlabcli.experiment import STOPPED_STATES
from iotlabcli.parser import common

NOT_STARTED_STATES = ("Waiting", "Hold", "toAckReservation", "toLaunch", "Launching")
STATE_STYLES = {
    "Waiting": "bold yellow",
    "toLaunch": "bold cyan",
    "Launching": "bold cyan",
    "Running": "bold green",
    "Finishing": "bold cyan",
    "Terminated": "dim",
    "Stopped": "dim",
    "Error": "bold red",
    # nodes
    "Alive": "green",
    "Busy": "yellow",
    "Suspected": "red",
    "Absent": "red",
    "Dead": "red",
}
DATE_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
DATE_NOT_SET = "1970-01-01T00:00:00Z"
UNKNOWN_POSITION = "-- -- --"
# result 0 of the deployment of a node, the word of the web portal
DEPLOYED = "success"
BAR_WIDTH = 30

# lines of the long outputs without --limit, under their titles: the testbed has
# more than 1600 nodes, and some users thousands of experiments
MAX_LINES = 50
# the same for the nodes in the displays drawn again, --watch and wait: they fit
# in a terminal of 24 lines
LIVE_LINES = 10
# titles of a table and the rule below
TITLE_LINES = 2
# options of iotlab-status that choose the nodes
TESTBED_FILTERS = "--site, --archi and --state"

# columns never made narrower, and those of numbers
NO_WRAP = ("Id", "State", "Node", "Duration", "Deployment", "Archi", "Power")
NUMBERS = ("Id", "Duration", "Count", "Mobile")

# MD5 hash put before the name of a firmware by the web portal, and by submit
# for two firmwares of the same name
HASHED_NAME_RE = re.compile(r"([0-9a-f]{8})[0-9a-f]{24}_(.+)")

# value and style of a cell
Cell = tuple[str, str]
FAILED: Cell = ("failed", "bold red")
# title of the result of the deployment
RESULT = "Deployment"
# nodes of a site and an archi, with the same cells
Groups = list[tuple[common.NodesGroup, tuple[Cell, ...]]]


def _text(value: Any, style: str = "") -> Text:
    """A text of the API, without the characters that drive a terminal"""
    shown = "".join(char if char.isprintable() else " " for char in str(value))
    return Text(shown, style)


def _state(value: str) -> Text:
    """State of an experiment or of a node"""
    return _text(value, STATE_STYLES.get(value, ""))


class _Nodes:  # pylint: disable=too-few-public-methods
    """Numbers of nodes in the short format, on several lines when they are
    too long: cut after a '+', never in a number
    :param one_line: the first ones on one line, then ..."""

    def __init__(self, nodes: str, one_line: bool = False) -> None:
        self.nodes = nodes
        self.parts = re.findall(r"[^+]+\+?", nodes)
        self.one_line = one_line

    def _cut(self, width: int) -> Iterator[str]:
        line = ""
        for part in self.parts:
            if line and len(line) + len(part) > width:
                yield line
                line = ""
            line += part
        yield line

    def __rich_console__(self, _: Console, options: ConsoleOptions) -> Iterator[Text]:
        lines = list(self._cut(options.max_width))
        if self.one_line and len(lines) > 1:
            lines = [list(self._cut(options.max_width - 3))[0] + "..."]
        yield _lines(lines)

    def __rich_measure__(self, _: Console, options: ConsoleOptions) -> Measurement:
        longest = max((len(part) for part in self.parts), default=0)
        return Measurement(longest, len(self.nodes)).with_maximum(options.max_width)


def _lines(lines: Iterable[str]) -> Text:
    """Lines of text in a cell"""
    return Text("\n").join(_text(line) for line in lines)


class _Table(Table):
    """A table whose cells are folded when they are too long, never cut"""

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> Iterator[Any]:
        narrowest = self.__rich_measure__(console, options.update(width=10000)).minimum
        if narrowest > options.max_width:
            # not enough room for the columns kept as they are
            for column in self.columns:
                column.no_wrap = False
        yield from super().__rich_console__(console, options)


class _ShortenedTable:  # pylint: disable=too-few-public-methods
    """A table, or when it has too many lines a shorter one and its note: the
    first with one line per row, or the last one"""

    def __init__(
        self, table: Table, shorter: Sequence[tuple[Table, str]], limit: int
    ) -> None:
        self.table = table
        self.shorter = shorter
        self.limit = limit
        # by width of the terminal: wait draws the nodes 10 times per second
        self.drawn: dict[int, list[Segment]] = {}

    def _choose(self, console: Console, options: ConsoleOptions) -> RenderableType:
        def lines(table: Table) -> int:
            return len(console.render_lines(table, options)) - TITLE_LINES

        if lines(self.table) <= self.limit:
            return self.table
        fitting = (item for item in self.shorter if lines(item[0]) == item[0].row_count)
        table, note = next(fitting, self.shorter[-1])
        return Group(table, "", note)

    def __rich_console__(
        self, console: Console, options: ConsoleOptions
    ) -> Iterator[Segment]:
        width = options.max_width
        if width not in self.drawn:
            chosen = self._choose(console, options)
            self.drawn[width] = list(console.render(chosen, options))
        yield from self.drawn[width]


def _table(columns: Sequence[str], rows: Iterable[Sequence[RenderableType]]) -> Table:
    """A table with these titles"""
    table = _Table(
        box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False, header_style="bold"
    )
    for title in columns:
        table.add_column(
            title,
            justify="right" if title in NUMBERS else "left",
            no_wrap=title in NO_WRAP,
            overflow="fold",
        )
    for row in rows:
        table.add_row(*row)
    return table


def _grid(
    rows: Iterable[tuple[RenderableType, RenderableType]], style: str = ""
) -> Table:
    """Names and values, aligned
    :param style: style of the names"""
    grid = Table.grid(padding=(0, 2, 0, 0))
    grid.add_column(style=style, no_wrap=True)
    grid.add_column(overflow="fold")
    for row in rows:
        grid.add_row(*row)
    return grid


# # # # # # # # # # #
# Dates, durations  #
# # # # # # # # # # #


def today() -> date:
    """The current day, in the local time"""
    return date.today()


def _date(value: str | None) -> datetime | None:
    """Local time of a date of the API, None when it is not set"""
    when = datetime.strptime(value or DATE_NOT_SET, DATE_FORMAT)
    when = when.replace(tzinfo=timezone.utc)
    return when.astimezone() if when.year > 1970 else None


def _moment(when: datetime, day: str = "") -> str:
    """Hour of a date of today, day and hour of another one
    :param day: what comes before the hour of a date of today"""
    if when.date() == today():
        return f"{day}{when:%H:%M}"
    return f"{when:%Y-%m-%d %H:%M}"


def _duration(exp: dict[str, Any], separator: str) -> str:
    """Duration in minutes: the one asked, after the one spent when the
    experiment has not reached it"""
    spent, asked = exp["effective_duration"], exp["submitted_duration"]
    if exp["state"] in NOT_STARTED_STATES or spent >= asked:
        return f"{asked} min"
    return f"{spent}{separator}{asked} min"


def _start(exp: dict[str, Any]) -> datetime | None:
    """Start of the experiment, None if it is not started. A reservation
    cancelled before its start starts and ends at the date asked"""
    start = exp.get("start_date")
    if exp["state"] in NOT_STARTED_STATES or start == exp.get("stop_date"):
        return None
    return _date(start)


def started(exp: dict[str, Any]) -> bool:
    """The experiment runs, or has run"""
    return _start(exp) is not None


def _expected_start(exp: dict[str, Any], sentence: str) -> str:
    """The start expected by the scheduler, when it has one"""
    expected = _date(exp.get("scheduled_date"))
    return f"{sentence} {_moment(expected)}" if expected else ""


def _expected_end(exp: dict[str, Any]) -> str:
    """The end of a running experiment"""
    start = _start(exp)
    if start is None or exp["state"] != "Running":
        return ""  # Finishing: stopped before, or already past
    return f", ends at {_moment(start + timedelta(minutes=exp['submitted_duration']))}"


# # # # # # # # # #
# One experiment  #
# # # # # # # # # #


def experiment_details(
    exp: dict[str, Any],
    deployment: dict[str, list[str]] | None = None,
    limit: int | None = None,
) -> Group:
    """State, time and nodes of an experiment
    :param deployment: the nodes per result of the deployment, once started
    :param limit: lines of the nodes, all of them with 0"""
    title = [_text(f"Experiment {exp['id']}", "bold"), _text(exp.get("name") or "")]
    title.append(_state(exp["state"]))
    facts: list[tuple[str, RenderableType]] = [
        ("Time", _time(exp)),
        _start_fact(exp),
        ("Nodes", _nodes_fact(exp, deployment)),
    ]
    return Group(
        Text("  ").join(part for part in title if part),
        "",
        _grid(facts + _scripts_facts(exp), "dim"),
        "",
        _experiment_nodes(exp, deployment, _limit(limit)),
    )


def _time(exp: dict[str, Any]) -> RenderableType:
    """How long the experiment lasts, when it starts or ends"""
    start = _start(exp)
    if exp["state"] in STOPPED_STATES:
        return _ended_time(exp, start)
    if start is None:
        return _duration(exp, "") + _expected_start(exp, ", expected to start at")
    return _running_time(exp)


def _ended_time(exp: dict[str, Any], start: datetime | None) -> str:
    """How long the experiment ran"""
    if start is None:
        return f"{exp['submitted_duration']} min, never started"
    stop = _date(exp.get("stop_date"))
    return _duration(exp, " of ") + (f", ended at {_moment(stop)}" if stop else "")


class _Progress:  # pylint: disable=too-few-public-methods
    """A progress bar and its text, the text alone on a narrow terminal"""

    def __init__(self, completed: int, total: int, text: str) -> None:
        self.text = text
        self.progress = ProgressBar(
            total=total,
            completed=min(completed, total),
            width=BAR_WIDTH,
            complete_style="green",
            finished_style="green",
        )

    def __rich_console__(
        self, _: Console, options: ConsoleOptions
    ) -> Iterator[RenderableType]:
        wide = BAR_WIDTH + 2 + len(self.text) <= options.max_width
        yield _grid([(self.progress, self.text)]) if wide else self.text


def _running_time(exp: dict[str, Any]) -> _Progress:
    """How long the experiment has been running, and its end"""
    text = _duration(exp, " of ") + _expected_end(exp)
    return _Progress(exp["effective_duration"], exp["submitted_duration"], text)


def _start_fact(exp: dict[str, Any]) -> tuple[str, str]:
    """When the experiment started, or was submitted"""
    start = _start(exp)
    submission = _date(exp.get("submission_date"))
    submitted = _moment(submission) if submission else "unknown"
    if start is None:
        return "Submitted", submitted
    return "Started", f"{_moment(start)} (submitted at {submitted})"


def _nodes_fact(
    exp: dict[str, Any], deployment: dict[str, list[str]] | None
) -> RenderableType:
    """Number of nodes, and the result of their deployment"""
    count = sum(
        node["nbnodes"] if isinstance(node, dict) else 1 for node in exp["nodes"]
    )
    if not deployment:
        return str(count)
    success = Text(f"{len(deployment.get('0', ()))} {DEPLOYED}", "green")
    failed = sum(len(nodes) for code, nodes in deployment.items() if code != "0")
    if not failed:
        return success
    return Text.assemble(f"{count}: ", success, ", ", (f"{failed} failed", "bold red"))


def _scripts_facts(exp: dict[str, Any]) -> list[tuple[str, RenderableType]]:
    """Scripts run on the frontends, their configuration files"""
    return [
        (
            name.capitalize(),
            _text(f"{association[f'{name}name']} on {_sites(association['sites'])}"),
        )
        for name, associations in (exp.get("siteassociations") or {}).items()
        for association in associations or ()
    ]


def _sites(sites: Iterable[str]) -> str:
    """Names of sites given with their domain"""
    return ", ".join(site.split(".")[0] for site in sites)


def launched_nodes(
    exp: dict[str, Any], deployment: dict[str, list[str]] | None = None
) -> RenderableType | None:
    """The nodes and what they run from the launch of the experiment, when OAR
    has chosen them. None before
    :param deployment: the nodes per result of the deployment, once started"""
    launched = exp["state"] in ("toLaunch", "Launching") or started(exp)
    if not launched or _asked_by_properties(exp):
        return None
    return _experiment_nodes(exp, deployment, LIVE_LINES)


def _asked_by_properties(exp: dict[str, Any]) -> bool:
    """The nodes are the properties asked, they are not chosen yet"""
    return any(isinstance(node, dict) for node in exp["nodes"])


def _experiment_nodes(
    exp: dict[str, Any], deployment: dict[str, list[str]] | None, limit: int
) -> RenderableType:
    """The nodes and what they run, one line per group of the same nodes. A
    shorter table when it has more lines than the limit, 0 for none"""
    nodes, columns = exp["nodes"], _nodes_columns(exp, deployment)
    titles = ["Site", "Archi", "Nodes", *columns]
    if _asked_by_properties(exp):
        rows = _alias_rows(nodes, columns)
        shorter = [(titles, rows)]
    else:
        rows = _physical_rows(_nodes_groups(nodes, columns))
        shorter = _short_physical_rows(nodes, columns, limit)
    table = _table(titles, rows)
    if limit == 0:
        return table
    note = f"iotlab-experiment get -p -i {exp['id']} --limit 0 shows all the nodes."
    return _ShortenedTable(
        table,
        [
            (_table(titles, rows[:limit]), _groups_note(len(rows), limit) + note)
            for titles, rows in shorter
        ],
        limit,
    )


def _groups_note(count: int, limit: int) -> str:
    """How many groups of nodes are shown, when it is not all of them"""
    return f"{limit} of {count} groups of nodes.\n" if count > limit else ""


def _nodes_columns(
    exp: dict[str, Any], deployment: dict[str, list[str]] | None
) -> dict[str, dict[str, Cell]]:
    """{title: {node: cell}}, without the columns that have nothing to show"""
    columns = {
        RESULT: {
            node: (DEPLOYED, "green") if code == "0" else FAILED
            for code, nodes in (deployment or {}).items()
            for node in nodes
        },
        "Firmware": _association(exp.get("firmwareassociations"), "firmware"),
        "Profile": _association(exp.get("profileassociations"), "profile"),
    }
    for name, associations in (exp.get("associations") or {}).items():
        columns[name.capitalize()] = _association(associations, name)
    return {title: cells for title, cells in columns.items() if cells}


def _association(
    associations: list[dict[str, Any]] | None, name: str
) -> dict[str, Cell]:
    """{node: cell} of an association of the nodes to files, profiles..."""
    associations = associations or []
    shown = _short_names({item[f"{name}name"] for item in associations})
    return {
        node: (shown[item[f"{name}name"]], "")
        for item in associations
        for node in item["nodes"]
    }


def _short_names(names: set[str]) -> dict[str, str]:
    """{name: name shown}: the hash of a firmware is only kept, made short, to
    tell apart two firmwares of the same name"""
    short = {name: HASHED_NAME_RE.sub(r"\2", name) for name in names}
    count = Counter(short.values())
    return {
        name: HASHED_NAME_RE.sub(r"\2 (\1)", name) if count[alone] > 1 else alone
        for name, alone in short.items()
    }


def _nodes_groups(nodes: Iterable[str], columns: dict[str, dict[str, Cell]]) -> Groups:
    """The nodes grouped by site, archi and cells"""
    same: dict[tuple[Cell, ...], list[str]] = {}
    for node in nodes:
        cells = tuple(column.get(node, ("", "")) for column in columns.values())
        same.setdefault(cells, []).append(node)
    groups = [
        (group, cells)
        for cells, members in same.items()
        for group in common.nodes_groups(members)
    ]
    return sorted(groups, key=lambda item: _group_key(item[0]))


def _physical_rows(groups: Groups) -> list[list[RenderableType]]:
    """Lines of the groups of nodes"""
    return [
        [
            _text(group.site),
            _text(group.archi),
            _Nodes(group.ids),
            *(_text(*cell) for cell in cells),
        ]
        for group, cells in groups
    ]


def _short_physical_rows(
    nodes: Iterable[str], columns: dict[str, dict[str, Cell]], limit: int
) -> list[tuple[list[str], list[list[RenderableType]]]]:
    """Titles and lines of the groups of nodes: one line each, with their count
    and their first numbers, the failed ones first. With what they run unless
    it makes too many groups, then without it, for the narrow terminals"""
    result = {name: cells for name, cells in columns.items() if name == RESULT}
    tables = []
    for shown in (columns, result):
        groups = _nodes_groups(nodes, shown)
        groups.sort(key=lambda item: FAILED not in item[1])
        rows = [
            [
                _text(group.site),
                _text(group.archi),
                str(_count(group)),
                _Nodes(group.ids, one_line=True),
                *(_text(*cell) for cell in cells),
            ]
            for group, cells in groups
        ]
        if len(groups) <= limit or shown is result:
            tables.append((["Site", "Archi", "Count", "Nodes", *shown], rows))
    return tables


def _count(group: common.NodesGroup) -> int:
    """Number of nodes of a group, one for a name that is not the one of a node"""
    return len(common.expand_short_nodes_list(group.ids)) if group.site else 1


def _group_key(group: common.NodesGroup) -> tuple[str, str, int]:
    """Order of the groups: site, archi and first number"""
    number = re.match(r"\d+", group.ids)
    return group.site, group.archi, int(number[0]) if number else 0


def _alias_rows(
    nodes: Iterable[dict[str, Any]], columns: dict[str, dict[str, Cell]]
) -> list[list[RenderableType]]:
    """Lines of the nodes asked by properties, not chosen yet"""
    return [
        [
            _text(node["properties"]["site"]),
            _text(node["properties"]["archi"]),
            _alias_nodes(node["nbnodes"], node["properties"].get("mobile")),
            *(_text(*cells.get(node["alias"], ("", ""))) for cells in columns.values()),
        ]
        for node in nodes
    ]


def _alias_nodes(count: int, mobile: Any) -> str:
    """5 nodes, 1 mobile node"""
    name = "mobile node" if mobile else "node"
    return f"{count} {name}{'s' if count > 1 else ''}"


# # # # # # # #
# Experiments #
# # # # # # # #


def experiments_list(answer: dict[str, Any], chosen: bool = False) -> RenderableType:
    """Experiments of the user, one per line
    :param chosen: with --limit or --offset, the last ones of the list if not"""
    columns = ("Id", "Name", "State")
    if chosen:
        return _experiments(answer["items"], columns)
    more = ", --offset and --limit a part of them"
    return _last_experiments(answer["items"], columns, MAX_LINES, more)


def testbed_experiments(
    answer: dict[str, Any], limit: int | None = None
) -> RenderableType:
    """Experiments of all the users, one per line
    :param limit: number of experiments shown, the last ones, all of them with 0"""
    columns = ("Id", "Name", "User", "State")
    return _last_experiments(answer["items"], columns, _limit(limit))


def _limit(limit: int | None) -> int:
    """Value of --limit, the default one if it is not given"""
    return MAX_LINES if limit is None else limit


def _last_experiments(
    items: list[dict[str, Any]], columns: Sequence[str], limit: int, more: str = ""
) -> RenderableType:
    """Table of the last experiments, and how many there are
    :param more: what the other options show, after --limit 0"""
    shown = items[-limit:]
    table = _experiments(shown, columns)
    if len(shown) == len(items):
        return table
    note = (
        f"The last {len(shown)} of {len(items)} experiments. --limit 0 shows them all"
    )
    return Group(table, "", f"{note}{more}.")


def _experiments(items: list[dict[str, Any]], columns: Sequence[str]) -> RenderableType:
    """Table of the experiments
    :param columns: the first ones, their names are the ones of the API"""
    if not items:
        return "No experiment"
    rows = (
        [
            *(_experiment_cell(exp, column.lower()) for column in columns),
            Text(str(exp["nb_nodes"]), justify="right"),
            _start_cell(exp),
            _duration(exp, " / "),
        ]
        for exp in items
    )
    return _table([*columns, "Nodes", "Start", "Duration"], rows)


def _experiment_cell(exp: dict[str, Any], name: str) -> Text:
    """Cell of a value of the API"""
    value = exp.get(name) or ""
    return _state(value) if name == "state" else _text(value)


def _start_cell(exp: dict[str, Any]) -> str:
    """Start of an experiment, or the one expected"""
    start = _start(exp)
    if start:
        return _moment(start, "today ")
    if exp["state"] in STOPPED_STATES:
        return ""
    return _expected_start(exp, "expected")


def active_experiments(answer: dict[str, list[int]]) -> RenderableType:
    """Ids of the experiments per state, the most advanced first"""
    if not answer:
        return "No experiment"
    states = sorted(answer, key=helpers.ACTIVE_STATES.index)
    return _grid(
        (_state(state), " ".join(str(exp_id) for exp_id in answer[state]))
        for state in states
    )


# # # # # # # # # # # # # #
# Results of the commands #
# # # # # # # # # # # # # #


def experiment_submitted(answer: dict[str, Any]) -> Text:
    """Experiment submitted, loaded or reloaded"""
    return _text(f"Experiment {answer['id']} submitted")


def experiment_stopped(answer: dict[str, Any]) -> Text:
    """Answer to the stop of an experiment"""
    return _text(f"Experiment {answer['id']}: {answer['status']}")


def experiment_state(exp: dict[str, Any]) -> Text:
    """State of an experiment on one line, and when it starts or ends"""
    when = _expected_end(exp)
    if exp["state"] == "Waiting":
        when = _expected_start(exp, ", expected to start at")
    return Text.assemble(f"Experiment {exp['id']}  ", _state(exp["state"]), when)


def experiment_archive(exp_id: int, _: str) -> str:
    """Archive of an experiment, written in the current directory"""
    return f"Experiment {exp_id} written to {exp_id}.tar.gz"


def description_checked(answer: dict[str, Any]) -> Group:
    """Description of an experiment and its files"""
    valid = _text(f"{answer['file']} is valid")
    if not answer["files"]:
        return Group(valid)
    return Group(valid, _grid([("Files", _lines(answer["files"].values()))], "dim"))


def nodes_results(answer: dict[str, list[str]], done: str = "done") -> RenderableType:
    """Nodes per result of a command, as they are given to the -l option
    :param done: name of the result 0"""
    rows = [
        (_result(int(code), len(nodes), done), _nodes_lines(nodes))
        for code, nodes in sorted(answer.items())
        if nodes
    ]
    return _grid(rows) if rows else "No node"


def scripts_results(answer: dict[str, dict[str, str]]) -> RenderableType:
    """Result of a command on the scripts of each site, their status if asked"""
    rows = [
        (_text(_sites([frontend])), _script_result(int(code), output.strip()))
        for code, outputs in sorted(answer.items())
        for frontend, output in sorted(outputs.items())
    ]
    return _grid(rows) if rows else "No site"


def _script_result(code: int, output: str) -> Text:
    """Running or Idle for the status, done for the other commands"""
    if code != 0:
        return _text(f"failed: {output}" if output else "failed", "bold red")
    return _state(output) if output else Text("done", "bold green")


def deployment_results(answer: dict[str, list[str]]) -> RenderableType:
    """Nodes per result of the deployment of an experiment"""
    return nodes_results(answer, DEPLOYED)


def _result(code: int, count: int, done: str) -> Text:
    """Number of nodes and name of a result"""
    if code == 0:
        return Text(f"{count} {done}", "bold green")
    return Text(f"{count} failed" + (f" ({code})" if code > 1 else ""), "bold red")


def _nodes_lines(nodes: Iterable[str]) -> Group:
    """Groups of nodes, one per line"""
    return Group(*(_Nodes(str(group)) for group in common.nodes_groups(nodes)))


# # # # #
# Nodes #
# # # # #


def nodes_list(
    answer: dict[str, Any], limit: int | None = None, filters: str = ""
) -> RenderableType:
    """Nodes, one per line
    :param limit: number of nodes shown, all of them with 0
    :param filters: options of the command that choose the nodes"""
    if not answer["items"]:
        return "No node"
    nodes = sorted(answer["items"], key=_node_key)
    shown = nodes[: _limit(limit) or None]
    rows = (
        [
            _text(node["network_address"]),
            _text(node["archi"]),
            _state(node["state"]),
            _text(_position(node)),
        ]
        for node in shown
    )
    table = _table(["Node", "Archi", "State", "Position"], rows)
    if len(shown) == len(nodes):
        return table
    note = (
        f"The first {len(shown)} of {len(nodes)} nodes. --limit 0 shows them all, "
        "-ni only their numbers."
    )
    if filters:
        note += f" {filters} choose them."
    return Group(table, "", note)


def testbed_nodes(answer: dict[str, Any], limit: int | None = None) -> RenderableType:
    """Nodes of the testbed, one per line"""
    return nodes_list(answer, limit, TESTBED_FILTERS)


def _node_key(node: dict[str, Any]) -> tuple[str, str, int]:
    """Order of the nodes: site, archi and number"""
    return _group_key(common.nodes_groups([node["network_address"]])[0])


def _position(node: dict[str, Any]) -> str:
    """Coordinates of a node, in meters"""
    position = " ".join(str(node.get(axis) or "").strip() for axis in "xyz").strip()
    return "" if position == UNKNOWN_POSITION else position


def experiment_nodes_ids(answer: dict[str, Any]) -> RenderableType:
    """Nodes of an experiment by site and archi, their numbers as in -l"""
    rows = sorted(
        (site, archi, ids)
        for item in answer["items"]
        for site, archis in item.items()
        for archi, ids in archis.items()
    )
    if not rows:
        return "No node"
    return _table(
        ["Site", "Archi", "Nodes"],
        ((_text(site), _text(archi), _Nodes(ids)) for site, archi, ids in rows),
    )


def testbed_nodes_ids(
    answer: dict[str, Any], limit: int | None = None
) -> RenderableType:
    """Nodes of the testbed by site, archi and state, their numbers as in -l
    :param limit: with more lines, the first numbers only, all of them with 0"""
    rows = sorted(
        (item["site"], archi["archi"], state["state"], state["ids"])
        for item in answer["items"]
        for archi in item["archis"]
        for state in archi["states"]
    )
    if not rows:
        return "No node"
    table = _groups_table(rows)
    if limit == 0:
        return table
    note = (
        "Some numbers are not shown. --limit 0 shows them all, "
        f"{TESTBED_FILTERS} choose the nodes."
    )
    shorter = _groups_table(rows, one_line=True)
    return _ShortenedTable(table, [(shorter, note)], _limit(limit))


def _groups_table(
    groups: Iterable[tuple[str, str, str, str]], one_line: bool = False
) -> Table:
    """Table of groups of nodes: site, archi, state and numbers"""
    return _table(
        ["Site", "Archi", "State", "Count", "Nodes"],
        (
            [
                _text(site),
                _text(archi),
                _state(state),
                str(len(common.expand_short_nodes_list(ids))),
                _Nodes(ids, one_line),
            ]
            for site, archi, state, ids in groups
        ),
    )


# # # # #
# Sites #
# # # # #


def sites_list(answer: dict[str, Any]) -> RenderableType:
    """Number of nodes per site and archi, and of the mobile ones"""
    rows = sorted(
        (item["site"], archi["archi"], archi["total"], archi["mobile"])
        for item in answer["items"]
        for archi in item["archis"]
    )
    columns = ["Site", "Archi", "Count"]
    if any(mobile for *_, mobile in rows):
        columns.append("Mobile")
    # without the mobile nodes when there are none
    return _table(columns, (map(_text, row[: len(columns)]) for row in rows))


def site_images(answer: dict[str, dict[str, Any]]) -> RenderableType:
    """Images of a site per archi, as they are given to image="""
    if not answer:
        return "No image"
    return _table(
        ["Archi", "Default", "Yocto images"],
        (
            [
                _text(archi),
                _text(images.get("default_image") or _yocto([images["default"]])),
                _text(_yocto(images["distros"])),
            ]
            for archi, images in sorted(answer.items())
        ),
    )


def _yocto(distros: Iterable[str | None]) -> str:
    """Yocto images of these distros"""
    return " ".join(f"yocto:{distro}" for distro in distros if distro)


# # # # # # #
# Profiles  #
# # # # # # #


def _settings(values: dict[str, Any], names: dict[str, str]) -> list[str]:
    """Settings of a measure, without the ones it does not have
    :param names: how each one is written"""
    return [
        text.format(_names(values[name]))
        for name, text in names.items()
        if values.get(name)
    ]


def _names(value: Any) -> str:
    """A value, or the ones of a list"""
    values = value if isinstance(value, list) else [value]
    return ", ".join(str(item) for item in values)


def _consumption(item: dict[str, Any]) -> Text:
    """The consumption measures and their settings, on two lines"""
    consumption = item.get("consumption") or {}
    measures = ("current", "power", "voltage")
    measured = [name for name in measures if consumption.get(name)]
    if not measured:
        return Text()
    settings = _settings(consumption, {"period": "{} us", "average": "avg {}"})
    return _lines([_names(measured), _names(settings)])


def _radio(item: dict[str, Any]) -> Text:
    """The radio measures, and the settings of the RSSI ones on a second line"""
    radio = item.get("radio")
    if not radio:
        return Text()
    names = {"period": "{} ms", "num_per_channel": "{} per channel"}
    measure = f"{radio['mode']} on {_names(radio['channels'])}"
    return _lines(filter(None, [measure, _names(_settings(radio, names))]))


def _outputs(item: dict[str, Any]) -> Text:
    """The formats of the files, and the streaming on another line"""
    outputs = item.get("outputs") or []
    files = _names([output for output in outputs if output != "streaming"])
    streaming = _streaming(item) if "streaming" in outputs else ""
    return _lines(filter(None, [files, streaming]))


def _streaming(item: dict[str, Any]) -> str:
    """streaming of radio every 100 ms to lab, without the default values"""
    names = {"streams": "of {}", "period": "every {} ms", "destinations": "to {}"}
    return " ".join(["streaming", *_settings(item.get("streaming") or {}, names)])


def _gpios(item: dict[str, Any]) -> Text:
    """GPIO lines whose events are measured"""
    return _text(_names((item.get("events") or {}).get("gpios", [])))


PROFILE_COLUMNS: dict[str, Callable[[dict[str, Any]], Text]] = {
    "Name": lambda item: _text(item["profilename"]),
    "Archi": lambda item: _text(item["nodearch"]),
    "Power": lambda item: _text(item["power"]),
    "Consumption": _consumption,
    "Radio": _radio,
    "Outputs": _outputs,
    "GPIO events": _gpios,
}


def profiles_list(profiles: list[dict[str, Any]]) -> RenderableType:
    """Monitoring profiles, the columns with something to show"""
    if not profiles:
        return "No profile"
    columns = {
        title: [cell(item) for item in profiles]
        for title, cell in PROFILE_COLUMNS.items()
        if title != "Power" or any(item["power"] != "dc" for item in profiles)
    }
    used = {title: cells for title, cells in columns.items() if any(cells)}
    return _table(list(used), zip(*used.values()))


def profile(answer: dict[str, Any]) -> RenderableType:
    """One monitoring profile"""
    return profiles_list([answer])


def profile_saved(answer: dict[str, Any]) -> Text:
    """Profile added or loaded"""
    return _text(f"Profile {answer['profilename']} saved")


def destinations_list(destinations: list[dict[str, Any]]) -> RenderableType:
    """Destinations of the streamed measures"""
    if not destinations:
        return "No destination"
    return _table(
        ["Name", "URL", "Auth", "Secret"],
        (
            [
                _text(item["name"]),
                _text(item["url"]),
                _text(item["auth"]),
                "yes" if item["secret_set"] else "no",
            ]
            for item in destinations
        ),
    )


# # # # # #
# Tokens  #
# # # # # #


def tokens_list(tokens: list[dict[str, Any]]) -> RenderableType:
    """Personal tokens of the user"""
    if not tokens:
        return "No token"
    views = [
        Group(_text(token["name"], "bold"), _grid(_token_facts(token), "dim"))
        for token in tokens
    ]
    # an empty line between two tokens
    return Group(*[line for view in views for line in ("", view)][1:])


def _token_facts(token: dict[str, Any]) -> list[tuple[str, RenderableType]]:
    """The id is the one iotlab-auth --revoke takes"""
    return [
        ("Id", _text(token["jti"])),
        ("Scopes", _text(", ".join(token["scopes"]))),
        ("Created", _token_date(token["created"])),
        ("Expires", _token_date(token["expires"])),
        ("Last used", _token_date(token["last_used"])),
    ]


def _token_date(value: str | None) -> str:
    """Local time of a date of a token, which may never come"""
    return _moment(datetime.fromisoformat(value).astimezone()) if value else "never"
