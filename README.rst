IoT-Lab cli-tools
=================

|PyPI| |CI| |Codecov|

IoT-LAB cli-tools provide a basic set of operations for managing IoT-LAB
experiments from the command-line.

License
-------

IoT-LAB cli-tools, including all examples, code snippets and attached
documentation is covered by the CeCILL v2.1 free software licence.

Commands
--------

IoT-LAB cli-tools are available through a shared entrypoint, ``iotlab``,
Many subcommands are available:

+------------------------------+----------------------------------------------------------------------------------------+
| Command                      | Functions                                                                              |
+==============================+========================================================================================+
| ``iotlab auth``              | configure account credentials                                                          |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab experiment``        | start, stop, query experiments                                                         |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab node``              | start, stop, reset nodes, update firmwares                                             |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab profile``           | manage nodes configurations                                                            |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab robot``             | manage robot nodes                                                                     |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab status``            | manage informations about testbed sites, nodes and running experiments                 |
+------------------------------+----------------------------------------------------------------------------------------+

Optional commands:
------------------

When `IoT-Lab SSH CLI Tools <https://github.com/iot-lab/ssh-cli-tools>`_ is installed:

+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab ssh``               | run commands on A8 open nodes through SSH                                              |
+------------------------------+----------------------------------------------------------------------------------------+

When `IoT-Lab OML plot Tools <https://github.com/iot-lab/oml-plot-tools>`_ is installed:

+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab plot traj``         | plot robot trajectory                                                                  |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab plot consum``       | plot node consumption                                                                  |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab plot radio``        | plot node sniffer results                                                              |
+------------------------------+----------------------------------------------------------------------------------------+

When `IoT-Lab Aggregation Tools <https://github.com/iot-lab/aggregation-tools>`_ is installed:

+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab serial``            | aggregate node serial link                                                             |
+------------------------------+----------------------------------------------------------------------------------------+
| ``iotlab sniffer``           | aggregate node sniffer link                                                            |
+------------------------------+----------------------------------------------------------------------------------------+


Commands are self-documented, and usually have sub-commands which are
also self-documented. Use e.g:

::

    iotlab-node --help
    iotlab-profile add --help

Output
------

On a terminal, the commands show their results in tables. The nodes are
written as in the ``-l`` option:

::

    $ iotlab-experiment get -p
    Experiment 421337  rpl-convergence  Running

    Time     ============                    12 of 30 min, ends at 14:32
    Started  14:02 (submitted at 14:01)
    Nodes    12: 11 success, 1 failed

    Site       Archi   Nodes      Deployment   Firmware       Profile
    ---------------------------------------------------------------------
    grenoble   m3      1          success      rpl-root.elf   consumption
    grenoble   m3      2-6+8-10   success      rpl-node.elf
    grenoble   m3      7          failed       rpl-node.elf
    saclay     a8      101+103    success

``iotlab-experiment get -p --watch`` displays the experiment until its end.
Ctrl-C leaves the display, the experiment goes on. It needs a terminal: a
notebook cell is not redrawn.

``iotlab-experiment wait`` shows the state of the experiment until it runs, with
the start expected by the scheduler and the time spent to wait. The nodes are
shown as soon as the scheduler has chosen them, then the result of their
deployment:

::

    $ iotlab-experiment wait
    Experiment 421337  Launching  12 s

    Site       Archi   Nodes     Firmware
    -------------------------------------------
    grenoble   m3      1         rpl-root.elf
    grenoble   m3      2-10      rpl-node.elf
    saclay     a8      101+103

The long outputs are shortened, with a note that tells it: the nodes of
``iotlab-status --nodes`` and ``iotlab-experiment get --nodes`` stop at the first
50, the experiments of ``iotlab-experiment get --list`` and ``iotlab-status
--experiments-running`` are the last 50, and ``iotlab-status --nodes-ids`` cuts
the numbers of each group of nodes when it is longer than 50 lines. ``--limit``
changes this number, ``--limit 0`` shows everything.

The nodes of a large experiment are shortened after 50 lines in
``iotlab-experiment get -p``, after 10 lines with ``--watch`` and in
``iotlab-experiment wait``: one line per group of nodes, with their count and
their first numbers, the failed ones first.

In a pipe, a file or ``$(...)``, the commands print the JSON answer of the
API, for the scripts. ``--json`` prints it on a terminal too, ``--jmespath``
and ``--format`` query and format it: see FORMAT_OUTPUT_EXAMPLES.md.

In a notebook (JupyterLab), a ``!`` cell shows the tables, and Python code gets
the JSON: ``answer = !iotlab-experiment get -p``. ``iotlab-experiment wait``
prints one line per state in a cell, then the nodes.

Description
-----------

The cli-tools leverage the IoT-LAB ``REST API`` and simply wrap calls to
module ``iotlabcli``, which is a Python client for the API.

The cli-tools come as an installable Python package.

To install cli-tools from Pypi, use ``pip install iotlabcli``.

To install cli-tools from source, use ``pip install --user .``

Installing cli-tools automatically fetches additional dependencies as
needed.

Further documentation: https://github.com/iot-lab/iot-lab/wiki/CLI-Tools

.. |PyPI| image:: https://badge.fury.io/py/iotlabcli.svg
   :target: https://badge.fury.io/py/iotlabcli
   :alt: PyPI package status

.. |CI| image:: https://github.com/iot-lab/cli-tools/workflows/CI/badge.svg
    :target: https://github.com/iot-lab/cli-tools/actions?query=workflow%3ACI+branch%3Amain
    :alt: CI status

.. |Codecov| image:: https://codecov.io/gh/iot-lab/cli-tools/branch/main/graph/badge.svg
   :target: https://codecov.io/gh/iot-lab/cli-tools/branch/main
   :alt: Codecov coverage status
