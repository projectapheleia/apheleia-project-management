.. _workpackages:

Workpackages
============

Overview
--------

Workpackages break a :doc:`project <projects>` into areas of work, and record which :doc:`resources <resources>` \
are allocated to that work and when. They describe the plan: how much effort is expected to be spent.

Progress against the plan is recorded by :doc:`tasks <tasks>`.

Fields
------

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - Field
     - Required
     - Description
   * - ``workpackage``
     - Yes
     - Name of the workpackage
   * - ``project``
     - Yes
     - Name of the project this workpackage belongs to, or a list of names for a workpackage shared by several \
       projects. Other projects can also share it with a reference, see below
   * - ``description``
     - No
     - Description of the workpackage
   * - ``milestone``
     - No
     - Milestone the workpackage is working towards, see below
   * - ``estimate``
     - No
     - Original estimate of the effort for the workpackage, e.g. ``5 mm``, see below
   * - ``allocations``
     - No
     - List of resource allocations, see below

No other fields are permitted.

A workpackage can be defined before anyone is allocated to it, by leaving out ``allocations``. It is listed with \
its description, milestone and estimate, and has no dates, resources or effort until it is given allocations.

Allocations
-----------

Each entry in ``allocations`` has:

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - Field
     - Required
     - Description
   * - ``start``
     - Yes
     - First month or day of the allocation, ``YYYY-MM`` or ``YYYY-MM-DD``, or a relative date
   * - ``end``
     - Yes
     - Last month or day of the allocation, ``YYYY-MM`` or ``YYYY-MM-DD``, or a relative date
   * - ``resource``
     - Yes
     - Name of a resource defined in a :doc:`resources <resources>` file
   * - ``allocation``
     - Yes
     - Fraction of the resource's time allocated, from ``0`` to ``1``, where ``1.0`` is full time and ``0.5`` is \
       half time. It can also be written as a percentage, e.g. ``"50%"``

A date given as a month, ``YYYY-MM``, is the whole of that month: a ``start`` is its first day and an ``end`` is \
its last. A date given as a day, ``YYYY-MM-DD``, is that day. Both the ``start`` and the ``end`` are included.

The effort of an allocation is measured in person-months:

.. code-block:: text

    effort = allocation x number of months

For example an allocation of ``0.5`` from ``2026-07`` to ``2026-09`` is 3 months at half time, or 1.5 person-months.

A part month counts by the working days (Monday to Friday) of it that the allocation covers, as a fraction of the \
working days in the month. Four weeks from Monday ``2027-01-11`` to Friday ``2027-02-05`` covers 15 of the 21 \
working days of January and 5 of the 20 of February, so it is ``0.71 + 0.25 = 0.96`` months. The charts and the \
over allocation check count each month in the same proportions, so this allocation is 71% of January and 25% of \
February.

.. note::

   The ``allocation`` of a workpackage is a fraction from ``0`` to ``1``, while the ``availability`` of a \
   :doc:`resource <resources>` is a percentage from ``0`` to ``100``. Both can be written as a percentage with a \
   percent sign, e.g. ``"50%"``, which means the same in either. An allocation above ``1`` with no percent sign is \
   an error, since it cannot be told whether a percentage or several people was meant.

A resource can have several allocations to the same workpackage, for example to vary their allocation over \
time, and can be allocated to many workpackages at once. The start and end of the workpackage are taken \
from the earliest and latest of its allocations.

Relative dates
^^^^^^^^^^^^^^

The ``start`` and ``end`` of an allocation can be relative to a milestone or to the start or end of a project, \
written as for :doc:`milestones <milestones>`. The allocation then moves with the plan:

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Written as
     - Means
   * - ``start: "Project Alpha:start"``
     - The day Project Alpha starts
   * - ``end: "M1.date"``
     - The day M1 is due in the workpackage's own project
   * - ``start: "M1.date + 1 day"``
     - The day after M1 is due
   * - ``end: "start + 4 weeks"``
     - Four weeks after the start of this allocation
   * - ``end: "Project Beta:M2.end - 1 week"``
     - A week before M2 of Project Beta is due

A milestone named on its own is a milestone of the workpackage's project. A workpackage shared by several \
projects must name the project, e.g. ``"Project Alpha:M1.date"``. A relative date is a day, and both the \
``start`` and the ``end`` are included, so ``start + 4 weeks`` ends on the same day of the week as it starts.

.. literalinclude:: ../../../examples/milestones/relative/workpackages.yaml
    :language: yaml

Shared workpackages
-------------------

A workpackage that is part of several projects gives ``project`` as a list:

.. code-block:: yaml

      - workpackage: "Shared Library"
        project: ["Project Alpha", "Project Beta", "Project Gamma"]

Its allocations are what each resource gives the workpackage as a whole, and are shared equally between the \
projects. A resource allocated ``1.0`` for three months gives 3 person-months in all and 1 person-month to each of \
three projects, and is 100% allocated in those months, however many projects share the work. The ``estimate`` of \
the workpackage and the effort of its tasks are shared between the projects in the same way. The ``milestone`` is \
checked against the date each project gives it.

References
^^^^^^^^^^

When each project keeps its workpackages in its own file, a shared workpackage can be defined once, by one \
project, and referred to by the others. A reference has ``reference`` in place of ``workpackage``:

.. code-block:: yaml

      # In the workpackages of Project Alpha
      - workpackage: "Shared Library"
        project: "Project Alpha"
        milestone: "M1"
        allocations:
            - start: "2027-01"
              end: "2027-03"
              resource: "Mickey Mouse"
              allocation: 1.0

      # In the workpackages of Project Beta
      - reference: "Shared Library"
        project: "Project Beta"
        milestone: "M2"

.. list-table::
   :header-rows: 1
   :widths: 20 15 65

   * - Field
     - Required
     - Description
   * - ``reference``
     - Yes
     - Name of a workpackage defined elsewhere in the input
   * - ``project``
     - Yes
     - Name of the project that shares the workpackage, or a list of names
   * - ``milestone``
     - No
     - Milestone the workpackage works towards in this project. If left out, the ``milestone`` of the definition \
       is used, checked against the date this project gives it

A reference adds its project to the workpackage, exactly as if the definition had listed it: the allocations, \
the estimate and the task effort are shared equally between the project of the definition and every project \
that refers to it. The description, estimate and allocations are given once, in the definition, and a reference \
cannot give them. The order of the files does not matter.

Milestones
----------

A workpackage can be associated with a :doc:`milestone <milestones>` using ``milestone``. The workpackage must \
end by the date the project gives this milestone, compared to the month. Starting before the previous milestone \
is fine.

Workpackages that end after their milestone, or whose milestone has no date in the project, are marked \
``OUTSIDE MILESTONE`` with the reason in the workpackage tables, and listed under *Workpackages Outside Milestone* \
on the project summary. Workpackages with no ``milestone`` are not checked.

Estimates
---------

A workpackage can be given the effort it was originally estimated at using ``estimate``: a number followed by a unit.

.. list-table::
   :header-rows: 1
   :widths: 15 25 60

   * - Unit
     - Meaning
     - Equivalent
   * - ``md``
     - Man-days
     - 20 man-days is 1 man-month
   * - ``mw``
     - Man-weeks
     - 5 man-days is 1 man-week, or 4 man-weeks is 1 man-month
   * - ``mm``
     - Man-months
     - The unit of allocated effort
   * - ``my``
     - Man-years
     - 1 man-year is 12 man-months

Spaces are optional and the unit is not case sensitive, so ``5 mm``, ``5mm`` and ``5 MM`` are the same. The number \
can have decimals, e.g. ``2.5 mm``.

The report adds up the effort allocated to the workpackage (allocation x months, over all its allocations) and \
compares it with the estimate. A workpackage allocated more than its estimate is marked ``OVER ESTIMATE`` in red, \
with how far over it is, in the workpackage tables and its own page, and listed under *Workpackages Over Estimate* \
on the project summary. A workpackage within its estimate shows how much of it is allocated, and one with no \
``estimate`` is not checked.

Every table of workpackages has a *Units* select box, to show effort in man-years (``my``), man-months (``mm``, \
the default), man-weeks (``mw``) or man-days (``md``). It changes the effort, estimate and allocated columns and \
the messages in them, on every table on the page, and is remembered by the browser for other pages.

Task Effort
-----------

The tasks of a workpackage (those that give its name as their ``workpackage``, see :doc:`tasks`) are checked \
against the workpackage:

Task forecast against the allocation
    The effort spent plus the effort remaining of all its tasks is what they are now expected to need. If it is \
    more than the effort allocated to the workpackage, the workpackage is marked ``TASKS OVER ALLOCATION`` with \
    how much more is needed. This catches workpackages whose tasks have grown, or that have more tasks than were \
    planned for, before the allocation runs out.

Task estimates against the estimate
    The original estimates of its tasks are added up. If the workpackage has an ``estimate`` and they come to \
    more than it, the workpackage is marked ``TASKS OVER ESTIMATE``: the work was broken down into more than \
    was estimated for it.

Tasks with no estimate add nothing to the task estimates, so the number of them is shown alongside. A \
workpackage with no tasks is not checked.

The checks are shown in a *Task Effort* table on the workpackages overview, the *Workpackages* tab of each \
project and the *Tasks* tab of each workpackage, and the workpackages that fail either check are listed under \
*Workpackages Over Task Effort* on the project summary. The table has a *Units* select box like every other \
table of effort.

Mistakes that are caught
------------------------

An estimate, an allocation or a reference that cannot be understood stops the report with a message starting \
``ERROR :`` naming the workpackage, and no report is produced.

.. list-table::
   :header-rows: 1
   :widths: 40 60

   * - Problem
     - How to fix it
   * - A number with no unit, such as ``"5"`` or ``5``
     - Add a unit, e.g. ``"5 mm"``
   * - An unknown unit, such as ``weeks``
     - Use ``md``, ``mw``, ``mm`` or ``my``
   * - Something that is not a number, such as ``"lots mm"``
     - Write a number followed by a unit
   * - An estimate of zero or less
     - Use an estimate greater than 0, or remove it
   * - An allocation above ``1``, such as ``50``
     - Use a fraction of full time, e.g. ``0.5``, or a percentage with a percent sign, e.g. ``"50%"``
   * - An allocation that is not a number, or a percentage outside ``0%`` to ``100%``
     - Use a number from ``0`` to ``1``, or a percentage from ``"0%"`` to ``"100%"``
   * - An allocation with no ``start``, ``end``, ``resource`` or ``allocation``
     - Give all four
   * - A ``start`` or ``end`` that is not a date, or is a date in another form, such as ``"March 2027"``
     - Use ``YYYY-MM`` for a whole month, ``YYYY-MM-DD`` for a day, or a relative date
   * - A relative date that refers to a milestone or project that is not defined, or that has no date
     - Check the spelling, and that the project gives the milestone a date
   * - A relative date in a shared workpackage that names a milestone without its project
     - Name the project, e.g. ``"Project Alpha:M1.date"``
   * - A ``start`` and ``end`` that are each relative to the other
     - Give one of them a date
   * - An allocation that ends before it starts
     - Swap or correct the dates
   * - A list of projects that is empty or names a project twice
     - Name each project the workpackage belongs to once
   * - A workpackage with no ``project``
     - Name the project it belongs to
   * - A reference to a workpackage that is not defined
     - Check the spelling of the name, or define the workpackage
   * - A reference from a project the workpackage already belongs to
     - Remove the reference, or the project from the definition
   * - A reference that gives anything other than ``project`` and ``milestone``
     - Give the description, estimate and allocations in the definition only

The ``examples/workpackages/errors`` directory has a small example of each of these.

A workpackage that starts before a project it belongs to starts, or ends after it ends, is probably a mistake but \
may be intended. It is reported as a line starting ``WARNING :`` and the report is still produced:

.. code-block:: text

    WARNING : workpackage Late Finish ends 2027-08-31, after project Project Alpha ends (2027-06-30)

The ``workpackages/outside_project`` example gives four such warnings, two for milestones and two for workpackages.

Two other things are reported in the same way:

- A workpackage, or a reference to one, that names a project that is not defined. The project has no page, so the \
  work appears under no project.
- An allocation that covers no working days, such as a Saturday and Sunday. It counts no effort.

.. code-block:: text

    WARNING : workpackage Shared Library belongs to project Project Delta, which is not defined
    WARNING : workpackage Weekend Work allocation 1 (2027-01-02 to 2027-01-03) covers no working days, so it counts no effort

The ``workpackages/warnings`` example gives three such warnings.

Example
-------

.. literalinclude:: ../../../examples/simple/workpackages.yaml
    :language: yaml

The effort allocated to a project's workpackages, stacked by resource:

.. image:: /images/workpackage_allocations.png
   :align: center

The ``workpackages/estimates`` example has a workpackage with no estimate, one with a generous estimate, one with \
a low estimate (so it is over) and one allocated exactly its estimate:

.. literalinclude:: ../../../examples/workpackages/estimates/workpackages.yaml
    :language: yaml

The ``workpackages/days`` example has allocations given to the day and as a percentage, next to the same effort \
given in whole months:

.. literalinclude:: ../../../examples/workpackages/days/workpackages.yaml
    :language: yaml

The ``workpackages/shared`` example has a workpackage shared by three projects:

.. literalinclude:: ../../../examples/workpackages/shared/workpackages.yaml
    :language: yaml

The ``workpackages/references`` example has the same workpackage defined by one project and referred to by two \
others, each from its own file, and a workpackage with no allocations yet:

.. literalinclude:: ../../../examples/workpackages/references/workpackages.yaml
    :language: yaml

.. literalinclude:: ../../../examples/workpackages/references/workpackages_beta.yaml
    :language: yaml

The ``workpackages/task_effort`` example has a workpackage whose tasks fit, one whose tasks need more than is \
allocated, one whose task estimates add up to more than its estimate, one with a task with no estimate and one \
with no tasks:

.. literalinclude:: ../../../examples/workpackages/task_effort/workpackages.yaml
    :language: yaml
