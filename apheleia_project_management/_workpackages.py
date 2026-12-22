from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go

from ._burn import add_burnchart, workpackage_allocation
from ._charts import INK, SCALES, aggregate_by_period, color_map, gantt, stacked_bar
from ._containers import Container, containers
from ._dates import offset, parse_relative, project_dates
from ._tasks import (
    MISSING,
    TASK_ESTIMATE_HELP,
    add_over_estimate,
    create_task_progress_by_task,
    create_task_timeline,
    project_milestones,
    task_info,
    task_summary_stats,
    task_summary_table,
)
from ._utils import (
    DAYS_PER_MONTH,
    allocation_date,
    allocation_months,
    format_months,
    month_shares,
    parse_effort,
    smart_date_converter,
    today_markers,
    warn,
    with_columns,
    working_days,
)

OUTSIDE = '<span class="badge badge-missing">OUTSIDE MILESTONE</span>'
""" Shown against a workpackage whose dates do not fall within its milestone """

WITHIN = '<span class="badge badge-upcoming">Within milestone</span>'
""" Shown against a workpackage whose dates fall within its milestone """

MILESTONE_HELP = ("Milestone is the milestone the workpackage is working towards. The workpackage must end by the date of "
                  "this milestone, to the month; starting earlier is fine. Workpackages that end after their milestone, or "
                  "whose milestone has no date in the project, are marked OUTSIDE MILESTONE.")
""" Hover guidance for the milestone columns """


OVER = '<span class="badge badge-over">OVER ESTIMATE</span>'
""" Shown against a workpackage whose allocations total more than its estimate """

UNDER = '<span class="badge badge-upcoming">Within estimate</span>'
""" Shown against a workpackage whose allocations total no more than its estimate """

NO_ESTIMATE = "No estimate"
""" Shown against a workpackage with no estimate """

ESTIMATE_HELP = ("Estimate is the effort the workpackage was originally estimated at. Allocated is the total effort allocated "
                 "to it (allocation x months, summed over its allocations). Workpackages whose allocated effort is more than "
                 "their estimate are marked OVER ESTIMATE. Workpackages with no estimate cannot be checked.")
""" Hover guidance for the estimate columns """

TASKS_OVER_ALLOCATION = '<span class="badge badge-over">TASKS OVER ALLOCATION</span>'
""" Shown against a workpackage whose tasks need more effort than is allocated to it """

TASKS_OVER_ESTIMATE = '<span class="badge badge-over">TASKS OVER ESTIMATE</span>'
""" Shown against a workpackage whose task estimates add up to more than its own estimate """

TASKS_WITHIN = '<span class="badge badge-upcoming">Within allocation</span>'
""" Shown against a workpackage whose tasks fit within its allocation and estimate """

TASK_EFFORT_HELP = ("Compares the tasks of each workpackage with the workpackage. Task forecast is the effort spent plus the "
                    "effort remaining of all its tasks, and task estimates the sum of their original estimates. A workpackage "
                    "is marked TASKS OVER ALLOCATION when its task forecast is more than the effort allocated to it, and TASKS "
                    "OVER ESTIMATE when its task estimates add up to more than its own estimate. Tasks with no estimate add "
                    "nothing to the task estimates, so these are counted. Workpackages with no tasks cannot be checked.")
""" Hover guidance for the task effort tables """

ALLOCATION_FIELDS = ("start", "end", "resource", "allocation")
""" Fields every allocation of a workpackage must give """

def parse_allocation(value, where : str) -> float:
    """
    Convert the allocation given for a resource to a fraction of full time

    An allocation is a number from 0 to 1, where 1.0 is full time, or a percentage written with a percent sign,
    e.g. ``"50%"``. A number above 1 is rejected rather than read as a percentage or as several people, since it
    cannot be told which was meant.

    :param value: Allocation as given in the input file
    :param where: What the allocation belongs to, for error messages
    :type where: str
    :return: Fraction of full time, from 0 to 1
    :rtype: float
    :raises ValueError: If the allocation is not a number or is out of range
    """

    hint = 'An allocation is a fraction of full time from 0 to 1, e.g. 0.5, or a percentage, e.g. "50%"'
    number, percentage = None, False
    if isinstance(value, str):
        text = value.strip()
        percentage = text.endswith("%")
        try:
            number = float(text.rstrip("%").strip())
        except ValueError:
            number = None
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        number = float(value)

    if number is None or pd.isna(number):
        raise ValueError(f"{where} has an invalid allocation: {value!r}. {hint}")
    if percentage:
        if not 0 <= number <= 100:
            raise ValueError(f"{where} has an allocation of {value!r}, which is not between 0% and 100%. {hint}")
        return number / 100
    if not 0 <= number <= 1:
        raise ValueError(f"{where} has an allocation of {value!r}, which is not between 0 and 1. {hint}")
    return number

REFERENCE_FIELDS = ("reference", "project", "milestone")
""" Fields a reference to a workpackage can give """

NO_ALLOCATIONS = "No resources have been allocated to this workpackage yet."
""" Shown in place of the charts of a workpackage that has no allocations """

def project_list(definition : dict, where : str) -> list:
    """
    The projects a workpackage definition or a reference to one names

    :param definition: Workpackage definition or reference
    :type definition: dict
    :param where: What the definition is, for error messages
    :type where: str
    :return: Names of the projects, in the order given
    :rtype: list
    :raises ValueError: If there is no project, or a list of projects is empty or names one twice
    """

    projects = definition.get("project")
    if isinstance(projects, list):
        if not projects:
            raise ValueError(f"{where} has an empty list of projects")
        repeated = sorted({str(p) for p in projects if projects.count(p) > 1})
        if repeated:
            raise ValueError(f"{where} lists a project more than once: {', '.join(repeated)}")
        return list(projects)
    if projects is None or (isinstance(projects, float) and pd.isna(projects)) or str(projects).strip() == "":
        raise ValueError(f"{where} has no project")
    return [projects]

def merge_references(definitions : list[dict]) -> tuple[list[dict], dict]:
    """
    Add the projects that refer to a workpackage to its definition

    A workpackage is defined once, for the project or projects it names. Another project shares it with a reference:
    an entry with ``reference`` in place of ``workpackage``, naming the workpackage, and its own ``project``. A
    reference can give the ``milestone`` the workpackage works towards in its project, which is otherwise the
    milestone of the definition.

    :param definitions: Workpackage definitions and references
    :type definitions: list[dict]
    :return: The definitions, each with every project that shares it, and the milestone of each (workpackage, project)
             given by a reference
    :rtype: tuple[list[dict], dict]
    :raises ValueError: If a reference is invalid or names a workpackage that is not defined
    """

    defined = [d for d in definitions if "reference" not in d]
    projects = {d["workpackage"] : project_list(d, f"workpackage {d['workpackage']}") for d in defined}
    milestones = {}

    for r in definitions:
        if "reference" not in r:
            continue
        name = r["reference"]
        where = f"reference to workpackage {name}"
        unexpected = sorted(set(r) - set(REFERENCE_FIELDS))
        if unexpected:
            raise ValueError(f"{where} has unexpected fields: {', '.join(unexpected)}. A reference shares a workpackage "
                             f"defined elsewhere with another project. Expected fields are: {', '.join(REFERENCE_FIELDS)}")
        if name not in projects:
            raise ValueError(f"{where}: no workpackage of that name is defined")
        for project in project_list(r, where):
            if project in projects[name]:
                raise ValueError(f"workpackage {name} is given project {project} more than once")
            projects[name].append(project)
            if r.get("milestone") is not None:
                milestones[(name, project)] = r["milestone"]

    merged = [{**d, "project" : projects[d["workpackage"]] if len(projects[d["workpackage"]]) > 1 else projects[d["workpackage"]][0]}
              for d in defined]
    return merged, milestones

def allocation_days(allocation : dict, home : (str | None), where : str) -> dict:
    """
    First and last day of an allocation

    The start and end are each a month, a day (see allocation_date) or a relative date: a milestone or the start or
    end of a project, or the other date of the allocation, e.g. ``start + 4 weeks`` for an end. See parse_relative.

    :param allocation: Allocation as given in the input
    :type allocation: dict
    :param home: Project of the workpackage, or None if it is shared by several
    :type home: str | None
    :param where: What the allocation is, for error messages
    :type where: str
    :return: Dictionary with the start and end days
    :rtype: dict
    :raises ValueError: If a date cannot be read
    """

    days = {}

    def day(k, chain=()):
        if k in days:
            return days[k]
        value = allocation[k]
        relative = parse_relative(value)
        if relative is None or (relative["ref"] is None and relative["field"] == "date"):
            try:
                days[k] = allocation_date(value, last=(k == "end"))
            except (ValueError, TypeError) as e:
                raise ValueError(f"{where} has {k} {value!r}, which is not a date. Use YYYY-MM for a whole month, YYYY-MM-DD "
                                 f"for a day, or a relative date such as 'M1.date - 4 weeks'") from e
        elif relative["ref"] is None:
            # The other date of this allocation
            if relative["field"] == k or relative["field"] in chain:
                raise ValueError(f"{where} has {'an end' if k == 'end' else 'a ' + k} that depends on itself")
            days[k] = offset(day(relative["field"], (*chain, k)), relative).normalize()
        else:
            days[k] = project_dates().lookup(relative, home, where).normalize()
        return days[k]

    return {k : day(k) for k in ("start", "end")}

def resolve_allocations(definitions : list[dict]) -> list[dict]:
    """
    Check the allocations of every workpackage and put them in the form the report works with

    The start and end of each allocation become its first and last day (see allocation_days) and its allocation a
    fraction of full time (see parse_allocation). A workpackage can belong to several projects. Its allocations are
    then shared equally between the projects, so that the resource is counted once however many projects share the
    work. A workpackage need not have any allocations yet.

    :param definitions: Workpackage definitions, with every project of each, see merge_references
    :type definitions: list[dict]
    :return: Copy of the definitions with the allocations resolved
    :rtype: list[dict]
    :raises ValueError: If an allocation is invalid
    """

    resolved = []
    for d in definitions:
        name = d.get("workpackage")
        allocations = d.get("allocations")
        if allocations is None or (isinstance(allocations, float) and pd.isna(allocations)):
            allocations = []
        if not isinstance(allocations, list) or not all(isinstance(a, dict) for a in allocations):
            raise ValueError(f"workpackage {name} allocations must be a list of allocations, each with: {', '.join(ALLOCATION_FIELDS)}")

        projects = d["project"] if isinstance(d["project"], list) else [d["project"]]
        home = projects[0] if len(projects) == 1 else None

        rows = []
        for i, a in enumerate(allocations, start=1):
            where = f"workpackage {name} allocation {i}"
            missing = [k for k in ALLOCATION_FIELDS if a.get(k) is None]
            if missing:
                raise ValueError(f"{where} has no {' or '.join(missing)}. Every allocation needs: {', '.join(ALLOCATION_FIELDS)}")

            days = allocation_days(a, home, where)
            if days["end"] < days["start"]:
                raise ValueError(f"{where} ends ({days['end']:%Y-%m-%d}) before it starts ({days['start']:%Y-%m-%d})")

            if working_days(days["start"], days["end"]) == 0:
                warn(f"{where} ({days['start']:%Y-%m-%d} to {days['end']:%Y-%m-%d}) covers no working days, so it counts no effort")

            rows.append({**a, **days, "allocation" : parse_allocation(a["allocation"], where) / len(projects)})

        # A project that is not defined has no page, so the workpackage would be missing from the report of any project
        for project in projects:
            if not project_dates().defined(project):
                warn(f"workpackage {name} belongs to project {project}, which is not defined")

        # Work planned outside the dates of a project it belongs to is probably a mistake
        if rows:
            first, last = min(r["start"] for r in rows), max(r["end"] for r in rows)
            for project in projects:
                start, end = project_dates().span(project)
                if start is not None and first < start:
                    warn(f"workpackage {name} starts {first:%Y-%m-%d}, before project {project} starts ({start:%Y-%m-%d})")
                if end is not None and last > end:
                    warn(f"workpackage {name} ends {last:%Y-%m-%d}, after project {project} ends ({end:%Y-%m-%d})")

        resolved.append({**d, "allocations" : rows})
    return resolved

def staffed(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    The workpackages that have allocations, and so dates

    :param summary_df: One row per workpackage
    :type summary_df: pd.DataFrame
    :return: The rows with a start date
    :rtype: pd.DataFrame
    """

    return summary_df[pd.to_datetime(summary_df["start"], errors="coerce").notna()]

class Workpackage(Container):

    def __init__(self, name : str, path : Path) -> None:
        """
        Constructor

        :param name: Name of container
        :type name: str
        :param path: Path to container
        :type path: Path
        :return: None
        """
        super().__init__("workpackage", name, path)

    def export_html(self) -> None:
        """
        Export html file

        :return: None
        """
        wp_start = self.summary_df['start'].min()
        wp_end = self.summary_df['end'].max()
        checked = check_milestones(self.summary_df)

        # Find all tasks relating to this workpackage
        tasks_df = None
        index = containers.get("tasks", {}).get("index")
        if index is not None and index.imported_df is not None and "workpackage" in index.imported_df.columns:
            tasks_df = index.imported_df[index.imported_df["workpackage"] == self.name]
            if tasks_df.empty:
                tasks_df = None

        # Summary: description, checks against the milestone, estimate and allocation, and the progress of the tasks
        tab = self.html.add_tab("Summary")
        description = self.summary_df["description"].dropna()
        tab.add_paragraph("Description", description.iloc[0] if len(description) else "No description has been provided for this workpackage.",
                          help="Description of the workpackage, as given in the workpackages input file.")

        if checked["milestone"].notna().any():
            tab.add_table("Milestone", checked[["workpackage", "milestone", "milestone range", "milestone check"]]
                          .rename(columns={"milestone check" : "check"}), help=MILESTONE_HELP)

        if self.summary_df["estimate"].notna().any():
            tab.add_table("Estimate", check_estimates(self.summary_df)[["workpackage", "estimate", "allocated", "estimate check"]]
                          .rename(columns={"estimate check" : "check"}), help=ESTIMATE_HELP, units=True)

        if tasks_df is not None:
            tab.add_table("Task Effort", task_effort_table(self.summary_df), help=TASK_EFFORT_HELP, units=True)
            tab.add_summary("Task Progress Summary", task_summary_stats(tasks_df),
                            help="Overall progress of every task in this workpackage. Overall progress is the effort spent "
                                 "as a percentage of effort spent plus remaining. Forecast finish is the latest forecast "
                                 "completion of any task.")
            add_over_estimate(tab, tasks_df)
        else:
            tab.add_paragraph("Tasks", "No tasks have been recorded for this workpackage.")

        # Timeline of the workpackage and its tasks
        tab = self.html.add_tab("Timeline")
        has_allocations = not self.imported_df.empty
        if has_allocations:
            tab.add_chart("Workpackage Timeline", gantt(
                                                            checked,
                                                            "",
                                                            ("start", "Start Date"),
                                                            ("end", "End Date"),
                                                            ("workpackage", "Workpackage Name"),
                                                            markers=today_markers(),
                                                            description="description",
                                                            link_key="workpackage",
                                                            milestones=("milestone", "milestone date"),
                                                        )
            )
        else:
            tab.add_paragraph("Workpackage Timeline", NO_ALLOCATIONS + " Its dates are those of its allocations.")
        if tasks_df is not None:
            markers = today_markers()
            if has_allocations:
                markers |= {"Workpackage Start" : wp_start, "Workpackage End" : wp_end}
            tab.add_chart("Task Timeline", create_task_timeline(tasks_df, markers=markers))

        # Burndown and burnup of the tasks, forecast at the rate the workpackage is allocated
        tab = self.html.add_tab("Burnchart")
        deadline = None
        due = checked.dropna(subset=["milestone date"]) if "milestone date" in checked.columns else checked.iloc[0:0]
        if not due.empty:
            deadline = (f"Milestone {due['milestone'].iloc[0]}", due["milestone date"].iloc[0])
        add_burnchart(tab, tasks_df, {self.name : workpackage_allocation([self.name])}, "workpackage", deadline=deadline)

        # Add Resource allocation stacked bar to html
        tab = self.html.add_tab("Allocations")
        if has_allocations:
            tab.add_chart("Workpackage Allocations", create_allocation_chart(self.imported_df, "allocations.resource"))
        else:
            tab.add_paragraph("Workpackage Allocations", NO_ALLOCATIONS)

        # Progress of each task
        if tasks_df is not None:
            tab = self.html.add_tab("Tasks")
            tab.add_chart("Progress by Task", create_task_progress_by_task(tasks_df),
                          help="One bar per task in this workpackage. The first part is effort spent, the rest is effort "
                               "remaining (days), so the full length is the current estimate for the task. "
                               "Blue is effort within the original estimate (the black line), red is effort past it, so a late task ends in red. "
                               "Click a bar to open the task page.")
            tab.add_table("Tasks", task_summary_table(tasks_df), units=True,
                          help="Progress of every task in this workpackage. Remaining of 0 means the task is complete. "
                               + TASK_ESTIMATE_HELP)

        super().export_html()

class WorkPackages(Container):

    def __init__(self, name : str, path : Path) -> None:
        """
        Constructor

        :param name: Name of container
        :type name: str
        :param path: Path to container
        :type path: Path
        :return: None
        """
        super().__init__("workpackages", name, path)

    def import_data(self, definitions : list[dict]) -> None:
        """
        Import data from a list of dictionaries

        :param definitions: List of dictionaries
        :return: None
        """

        columns=[
                    "workpackage",
                    "project",
                    "allocations.start",
                    "allocations.end",
                    "allocations.resource",
                    "allocations.allocation",
                    "description",
                    "milestone",
                    "estimate"
                ]

        # A reference shares a workpackage defined elsewhere with another project
        definitions, milestones = merge_references(self.check_references(definitions))

        # No workpackages defined
        summary_columns = ["workpackage", "project", "start", "end", "resources", "effort", "description", "milestone", "estimate"]
        if not definitions:
            self.imported_df = pd.DataFrame(columns=columns)
            self.summary_df = pd.DataFrame(columns=summary_columns)
            return

        # Estimates in man-months, so that every report page uses the same parsed value
        estimates = {d["workpackage"] : parse_estimate(d.get("estimate"), d["workpackage"]) for d in definitions}

        # The dates of the allocations become days and their allocations fractions of full time, shared between the
        # projects of a workpackage that has several
        definitions = resolve_allocations(definitions)

        # Fields of the definitions. A workpackage with no allocations has no rows below, so they are checked here
        fields = pd.DataFrame([{k : v for k, v in d.items() if k != "allocations"} for d in definitions])
        self.validate_data(fields, pd.DataFrame(columns=columns))

        # Convert new data to dataframe: one row per allocation
        if any(d["allocations"] for d in definitions):
            self.imported_df = pd.json_normalize(
                                                    definitions,
                                                    record_path=["allocations"],
                                                    meta=[k for k in fields.columns],
                                                    record_prefix="allocations.",
                                                    errors="ignore"
            )
        else:
            self.imported_df = pd.DataFrame(columns=columns)

        # Columns with lists
        columns_with_lists = [
            col for col in self.imported_df.columns if self.imported_df[col].dropna().apply(lambda x: isinstance(x, list)).any()
        ]

        for col in columns_with_lists:
            self.imported_df = self.imported_df.explode(col)

        # Create a summary dataframe
        self.validate_data(self.imported_df, pd.DataFrame(columns=columns))
        self.imported_df = with_columns(self.imported_df, columns)
        frames = [summarize_df(self.imported_df[columns])] if not self.imported_df.empty else []

        # Workpackages with no allocations yet have no dates, resources or effort
        unstaffed = [{"workpackage" : d["workpackage"], "project" : p, "start" : pd.NaT, "end" : pd.NaT, "resources" : [],
                      "effort" : 0.0, "description" : d.get("description"), "milestone" : d.get("milestone")}
                     for d in definitions if not d["allocations"]
                     for p in (d["project"] if isinstance(d["project"], list) else [d["project"]])]
        if unstaffed:
            frame = pd.DataFrame(unstaffed)
            for col in ("start", "end"):
                frame[col] = pd.to_datetime(frame[col])
            frames.append(frame)
        self.summary_df = pd.concat(frames, ignore_index=True).sort_values(["workpackage", "project"], kind="stable").reset_index(drop=True)

        # A reference can give the milestone the workpackage works towards in its own project
        for df in (self.summary_df, self.imported_df):
            given = pd.Series([milestones.get(k) for k in zip(df["workpackage"], df["project"], strict=True)], index=df.index, dtype=object)
            df["milestone"] = given.where(given.notna(), df["milestone"])

        # The estimate of a workpackage shared by several projects is shared equally between them, like its allocations
        projects = self.summary_df.groupby("workpackage")["project"].transform("size")
        self.summary_df["estimate"] = self.summary_df["workpackage"].map(estimates).astype(float) / projects

        # Create child projects
        for p in definitions:
            name = p["workpackage"]
            self.children[name] = Workpackage(name, self.path)
            self.children[name].imported_df = self.imported_df[self.imported_df["workpackage"] == name]
            self.children[name].summary_df = self.summary_df[self.summary_df["workpackage"] == name]

    def check_references(self, definitions : list[dict]) -> list[dict]:
        """
        Check every definition is a workpackage or a reference to one, with a name, and no workpackage is defined twice

        :param definitions: Workpackage definitions and references
        :type definitions: list[dict]
        :return: The definitions
        :rtype: list[dict]
        """

        for d in definitions:
            if "reference" in d and "workpackage" in d:
                raise ValueError(f"workpackage {d['workpackage']} also has a reference ({d['reference']}). Give workpackage "
                                 f"to define a workpackage, or reference to share one defined elsewhere with another project")
            if "reference" in d and (d["reference"] is None or str(d["reference"]).strip() == ""):
                raise ValueError(f"reference to a workpackage does not name it: {d}")
        self.check_definitions([d for d in definitions if "reference" not in d], "workpackage")
        return definitions

    def export_html(self) -> None:
        """
        Export html file

        :return: None
        """

        if self.summary_df.empty:
            tab = self.html.add_tab("Workpackages")
            tab.add_paragraph("Workpackages", "No workpackages have been defined.")
            super().export_html()
            return

        # Add Timeline to html. Workpackages with no allocations have no dates to draw
        tab = self.html.add_tab("Timelines")
        if self.imported_df.empty:
            tab.add_paragraph("Workpackage Timelines", "No resources have been allocated to any workpackage yet.")
            tab = self.html.add_tab("Workpackages")
            tab.add_table("Workpackages", workpackage_table(self.summary_df), help=MILESTONE_HELP + " " + ESTIMATE_HELP, units=True)
            tab.add_table("Task Effort", task_effort_table(self.summary_df), help=TASK_EFFORT_HELP, units=True)
            super().export_html()
            return
        tab.add_chart("Workpackage Timelines", gantt(
                                                        check_milestones(staffed(self.summary_df)),
                                                        "",
                                                        ("start", "Start Date"),
                                                        ("end", "End Date"),
                                                        ("workpackage", "Workpackage Name"),
                                                        markers=today_markers(),
                                                        description="description",
                                                        link_key="workpackage",
                                                        milestones=("milestone", "milestone date"),
                                                    )
        )

        # Add Resource allocation stacked bar to html
        tab = self.html.add_tab("Allocations")
        tab.add_chart("Workpackage Allocations", create_allocation_chart(self.imported_df, "workpackage"))

        # Add table to html
        tab = self.html.add_tab("Workpackages")
        tab.add_table("Workpackages", workpackage_table(self.summary_df), help=MILESTONE_HELP + " " + ESTIMATE_HELP, units=True)
        tab.add_table("Task Effort", task_effort_table(self.summary_df), help=TASK_EFFORT_HELP, units=True)

        super().export_html()

def check_milestones(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    Check each workpackage falls within the range of its milestone

    A workpackage must end by the date of its milestone; starting early is fine. Allocations are
    compared to the month, so a workpackage that ends later in the month of its milestone is within it.
    A workpackage with a milestone that the project has not dated cannot be checked and is
    also flagged. Workpackages with no milestone are not checked.

    :param summary_df: One row per workpackage, with project, start, end and milestone columns
    :type summary_df: pd.DataFrame
    :return: Copy of the dataframe with milestone range, milestone check (html) and outside (bool) and milestone date columns
    :rtype: pd.DataFrame
    """

    df = summary_df.copy()
    ranges, checks, outside, dates = [], [], [], []

    for r in df.itertuples():
        milestone = getattr(r, "milestone", None)
        if not isinstance(milestone, str) or milestone.strip() == "":
            ranges.append("")
            checks.append("")
            outside.append(False)
            dates.append(pd.NaT)
            continue

        ms = project_milestones(r.project)
        due = ms[ms["milestone"] == milestone]
        if due.empty:
            ranges.append(MISSING)
            checks.append(f"{OUTSIDE} {milestone} has no date in {r.project}")
            outside.append(True)
            dates.append(pd.NaT)
            continue

        end = due["date"].iloc[0]
        ranges.append(f"by {end.date()}")
        dates.append(end)

        # A workpackage with no allocations has no dates to check
        if pd.isna(r.end):
            checks.append("No allocations")
            outside.append(False)
            continue

        problems = []
        if r.end.to_period("M") > end.to_period("M"):
            problems.append(f"ends {r.end:%Y-%m}, after {milestone} ({end:%Y-%m})")

        checks.append(f"{OUTSIDE} {'; '.join(problems)}" if problems else WITHIN)
        outside.append(bool(problems))

    df["milestone range"] = ranges
    df["milestone check"] = checks
    df["outside"] = outside
    df["milestone date"] = pd.to_datetime(pd.Series(dates, index=df.index))
    return df

def parse_estimate(value, workpackage : str = "") -> (float | None):
    """
    Convert an estimate to man-months

    An estimate is a number followed by a unit: md (man-days), mw (man-weeks), mm (man-months) or my (man-years), e.g.
    "5 mm". Whitespace between the number and unit is optional and the unit is not case sensitive.
    A man-month is 20 man-days and a man-year is 12 man-months.

    :param value: Estimate as given in the workpackage definition, or None / empty for no estimate
    :param workpackage: Name of the workpackage, for error messages
    :type workpackage: str
    :return: Estimate in man-months, or None if there is no estimate
    :rtype: float | None
    """

    return parse_effort(value, f"workpackage {workpackage} estimate {value!r}")

def project_count(workpackages : pd.Series) -> pd.Series:
    """
    Number of projects each workpackage belongs to: 1, or more for a workpackage given a list of projects

    :param workpackages: Names of workpackages
    :type workpackages: pd.Series
    :return: Number of projects of each, with the same index
    :rtype: pd.Series
    """

    index = containers.get("workpackages", {}).get("index")
    if index is None or index.summary_df is None or index.summary_df.empty:
        return pd.Series(1.0, index=workpackages.index)
    return workpackages.map(index.summary_df.groupby("workpackage").size()).fillna(1).astype(float)

def check_estimates(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    Check the effort allocated to each workpackage is not above its estimate

    Workpackages with no estimate are not checked.

    :param summary_df: One row per workpackage, with effort and estimate (NaN for none) columns, in man-months
    :type summary_df: pd.DataFrame
    :return: Copy of the dataframe with estimate and allocated as html, an estimate check (html) column and an
             over by column, the man-months allocated above the estimate (NaN for no estimate, 0 or less within it)
    :rtype: pd.DataFrame
    """

    df = summary_df.copy()
    checks = []

    for effort, estimate in zip(df["effort"].astype(float), df["estimate"].astype(float), strict=True):
        if pd.isna(estimate):
            checks.append(NO_ESTIMATE)
        elif effort > estimate + 1e-9:
            checks.append(f"{OVER} allocated {format_months(effort)} is {format_months(effort - estimate)} over "
                          f"the estimate of {format_months(estimate)}")
        else:
            checks.append(f"{UNDER} allocated {format_months(effort)} of {format_months(estimate)} ({effort / estimate:.0%})")

    df["over by"] = df["effort"].astype(float) - df["estimate"].astype(float)
    df["estimate"] = [format_months(e) if pd.notna(e) else "" for e in df["estimate"]]
    df["allocated"] = [format_months(e) for e in df["effort"]]
    df["estimate check"] = checks
    return df

def workpackages_over_estimate(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    The workpackages whose allocated effort is more than their estimate

    :param summary_df: One row per workpackage
    :type summary_df: pd.DataFrame
    :return: Workpackage, estimate, allocated and the reason it is over, worst first
    :rtype: pd.DataFrame
    """

    df = check_estimates(summary_df)
    df = df[df["over by"] > 1e-9].sort_values("over by", ascending=False)
    df = df[["workpackage", "estimate", "allocated", "estimate check"]]
    return df.rename(columns={"estimate check" : "problem"}).reset_index(drop=True)

def check_task_effort(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    Check the effort of the tasks of each workpackage against the workpackage

    The task forecast (spent plus remaining, summed over the workpackage's tasks) is checked against the
    effort allocated to the workpackage, and the sum of the task estimates against the workpackage's
    estimate, if it has one. Workpackages with no tasks are not checked. The effort of the tasks of a
    workpackage shared by several projects is shared equally between them, like its allocations and estimate.

    :param summary_df: One row per workpackage, with effort and estimate (NaN for none) columns, in man-months
    :type summary_df: pd.DataFrame
    :return: Copy of the dataframe with tasks, no_estimate, task_estimates, task_forecast and task_spent (man-months),
             over_allocation and over_estimate (man-months over, 0 or less within, NaN if not checked) and a task_check
             (html) column
    :rtype: pd.DataFrame
    """

    df = summary_df.copy().reset_index(drop=True)

    # Effort of the tasks of each of these workpackages, in man-days
    totals = pd.DataFrame(columns=["tasks", "no_estimate", "task_estimates", "task_forecast", "task_spent"])
    index = containers.get("tasks", {}).get("index")
    if index is not None and index.imported_df is not None and not index.imported_df.empty:
        status = index.imported_df
        t = task_info(status[status["workpackage"].isin(df["workpackage"])])
        totals = t.groupby("workpackage").agg(
            tasks=("task", "size"),
            no_estimate=("estimate", lambda x: int(x.isna().sum())),
            task_estimates=("estimate", "sum"),
            task_forecast=("total", "sum"),
            task_spent=("spent", "sum"),
        )

    totals = df[["workpackage"]].join(totals, on="workpackage").drop(columns="workpackage").astype(float).fillna(0)
    df["tasks"] = totals["tasks"].astype(int)
    df["no_estimate"] = totals["no_estimate"].astype(int)
    shared = project_count(df["workpackage"])
    for column in ("task_estimates", "task_forecast", "task_spent"):
        df[column] = totals[column] / DAYS_PER_MONTH / shared

    has_tasks = df["tasks"] > 0
    allocated = df["effort"].astype(float)
    estimate = df["estimate"].astype(float)
    df["over_allocation"] = (df["task_forecast"] - allocated).where(has_tasks)
    df["over_estimate"] = (df["task_estimates"] - estimate).where(has_tasks)

    checks = []
    for r in df.itertuples():
        if r.tasks == 0:
            checks.append("No tasks")
            continue

        a, e = float(r.effort), float(r.estimate)
        problems = []
        if r.task_forecast > a + 1e-9:
            problems.append(f"{TASKS_OVER_ALLOCATION} tasks need {format_months(r.task_forecast)} (spent + remaining), "
                            f"{format_months(r.task_forecast - a)} more than the {format_months(a)} allocated")
        if pd.notna(e) and r.task_estimates > e + 1e-9:
            problems.append(f"{TASKS_OVER_ESTIMATE} task estimates add up to {format_months(r.task_estimates)}, "
                            f"{format_months(r.task_estimates - e)} more than the workpackage estimate of {format_months(e)}")
        if not problems:
            share = f" ({r.task_forecast / a:.0%})" if a > 0 else ""
            problems.append(f"{TASKS_WITHIN} tasks need {format_months(r.task_forecast)} of the {format_months(a)} allocated{share}")

        text = "<br>".join(problems)
        if r.no_estimate:
            text += f"<br>{r.no_estimate} of {r.tasks} task(s) have no estimate and add nothing to the task estimates"
        checks.append(text)

    df["task_check"] = checks
    return df

def task_effort_table(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    The table comparing the tasks of each workpackage with it, with effort as html

    :param summary_df: One row per workpackage
    :type summary_df: pd.DataFrame
    :return: Dataframe for add_table
    :rtype: pd.DataFrame
    """

    return _task_effort_columns(check_task_effort(summary_df))

def _task_effort_columns(checked : pd.DataFrame) -> pd.DataFrame:
    """ The columns of the task effort table, from the output of check_task_effort """

    df = checked

    def months(v):
        return format_months(v) if pd.notna(v) else ""

    return pd.DataFrame({
        "workpackage" : df["workpackage"],
        "allocated" : [months(v) for v in df["effort"]],
        "estimate" : [months(v) for v in df["estimate"]],
        "tasks" : df["tasks"],
        "no estimate" : df["no_estimate"],
        "task estimates" : [months(v) for v in df["task_estimates"]],
        "task forecast" : [months(v) for v in df["task_forecast"]],
        "task spent" : [months(v) for v in df["task_spent"]],
        "task check" : df["task_check"],
    })

def workpackages_over_task_effort(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    The workpackages whose tasks need more effort than is allocated, or whose task estimates are more than its estimate

    :param summary_df: One row per workpackage
    :type summary_df: pd.DataFrame
    :return: Rows of task_effort_table with a problem, the furthest over its allocation first
    :rtype: pd.DataFrame
    """

    df = check_task_effort(summary_df)
    bad = (df["over_allocation"] > 1e-9) | (df["over_estimate"] > 1e-9)
    order = df.loc[bad, "over_allocation"].fillna(0).clip(lower=0).sort_values(ascending=False).index
    table = _task_effort_columns(df).loc[order]
    return table.rename(columns={"task check" : "problem"}).reset_index(drop=True)

def workpackage_table(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    The table of workpackages shown in the report: milestone and estimate checks, with effort as html

    :param summary_df: One row per workpackage
    :type summary_df: pd.DataFrame
    :return: Dataframe for add_table
    :rtype: pd.DataFrame
    """

    df = check_estimates(check_milestones(summary_df)).drop(columns=["outside", "milestone date", "over by"])
    df["effort"] = df["allocated"]
    return df.drop(columns=["allocated"])

def workpackages_outside_milestone(summary_df : pd.DataFrame) -> pd.DataFrame:
    """
    The workpackages that fall outside the range of their milestone

    :param summary_df: One row per workpackage
    :type summary_df: pd.DataFrame
    :return: Workpackage, milestone, milestone range, start, end and the reason it is outside
    :rtype: pd.DataFrame
    """

    df = check_milestones(summary_df)
    df = df[df["outside"]]
    df = df[["workpackage", "milestone", "milestone range", "start", "end", "milestone check"]]
    return df.rename(columns={"milestone check" : "problem"}).reset_index(drop=True)

def summarize_df(df : pd.DataFrame) -> pd.DataFrame:
    """
    Create a summarized dataframe

    :param df: Dataframe to summarize
    :type df: pd.DataFrame
    :return: pd.DataFrame
    :rtype: pd.DataFrame
    """

    # Effort of each allocation is the fraction of a person x the number of months, counting a part month by the
    # working days of it the allocation covers
    df = df.copy()
    start = pd.to_datetime(df["allocations.start"])
    end = pd.to_datetime(df["allocations.end"])
    months = pd.Series([allocation_months(s, e) for s, e in zip(start, end, strict=True)], index=df.index, dtype=float)
    df["allocations.allocation"] = df["allocations.allocation"].astype(float) * months

    # Define the aggregation rules
    agg_rules = {
        'allocations.start': 'min',
        'allocations.end': 'max',
        # Unique, in the order given, so the report is the same every time it is made
        'allocations.resource': lambda x: list(dict.fromkeys(x)),
        'allocations.allocation': 'sum',
        'description': 'first',
        'milestone': 'first'
    }

    # Group and apply
    df_reduced = df.groupby(['workpackage', 'project'], as_index=False).agg(agg_rules)

    # Rename columns to your desired output names
    df_reduced = df_reduced.rename(columns={
        'allocations.start': 'start',
        'allocations.end': 'end',
        'allocations.resource': 'resources',
        'allocations.allocation': 'effort'
    })
    df_reduced["start"] = df_reduced["start"].apply(smart_date_converter)
    df_reduced["end"] = df_reduced["end"].apply(smart_date_converter)

    return df_reduced

def create_allocation_chart(df : pd.DataFrame, groupby : str, available : pd.DataFrame=None) -> px.bar:
    """
    Create a stacked bar for allocations

    :param df: Dataframe to create chart from
    :type df: pd.DataFrame
    :param groupby: Column to stack the bars by
    :type groupby: str
    :param available: Optional dataframe with month and available (1.0 = full time) columns, drawn as a line over
                      the bars so that over allocation shows
    :type available: pd.DataFrame
    :return: Chart for each time scale
    :rtype: dict
    """

    # Function to return a list of month starts and ends
    def get_month_range(row):
        # 1. Convert to Timestamp if they aren't already
        start_dt = pd.to_datetime(row['allocations.start'])
        end_dt = pd.to_datetime(row['allocations.end'])

        # 2. Subtract 2 months from start, add 2 months to end
        # We use MonthBegin (MS) to ensure we hit the start of those padded months
        padded_start = start_dt - pd.DateOffset(months=2)
        padded_end = end_dt + pd.DateOffset(months=2)

        return pd.date_range(
            start=padded_start,
            end=padded_end,
            freq='MS',
            inclusive='both'
        )

    # Create a month column and explode it based on allocation start-end
    df = df.copy()
    df['month'] = df.apply(get_month_range, axis=1)
    df['_shares'] = [dict(month_shares(s, e)) for s, e in zip(df['allocations.start'], df['allocations.end'], strict=True)]
    df_monthly = df.explode('month')

    # Effort in each month is the allocation x the share of the month it covers, and nothing in the padding months
    df_monthly['allocations.allocation'] = [
        float(allocation) * shares.get(month, 0.0)
        for allocation, shares, month in zip(df_monthly['allocations.allocation'], df_monthly['_shares'], df_monthly['month'], strict=True)
    ]

    # Group by month and name to ensure overlapping entries are summed
    df_plot = df_monthly.groupby(['month', groupby], as_index=False)['allocations.allocation'].sum()

    # Hover text for each group
    descriptions = {}
    if "description" in df.columns and groupby == "workpackage":
        descriptions = df.groupby(groupby)["description"].first().fillna("").to_dict()

    # Same colour for the same name everywhere. Resources use the order of the resources page
    names = list(df_plot[groupby].unique())
    if groupby == "allocations.resource":
        index = containers.get("resources", {}).get("index")
        if index is not None and index.imported_df is not None:
            names = list(index.imported_df["resource"]) + names
    colors = color_map(names)

    # One chart per time scale. Effort is added up over each period
    figs = {}
    for scale, (_, x_label, tick_format, hover_format) in SCALES.items():
        figs[scale] = stacked_bar(
            aggregate_by_period(df_plot, "month", [groupby], "allocations.allocation", scale, "sum"),
            "",
            ("month", x_label),
            ("allocations.allocation", "Allocation (Months Effort)"),
            groupby,
            height=1000,
            bar_width={"Monthly" : 50, "Quarterly" : 80, "Yearly" : 120}[scale],
            descriptions=descriptions,
            link_key={"workpackage" : "workpackage", "project" : "project"}.get(groupby, "resource"),
            tickformat=tick_format,
            hover_date_format=hover_format,
            colors=colors,
        )

        # Effort available in each period, adding up the months like the allocations
        if available is not None and not available.empty:
            line = aggregate_by_period(available.assign(_all=""), "month", ["_all"], "available", scale, "sum")
            figs[scale].add_trace(go.Scatter(
                x=line["month"],
                y=line["available"],
                mode="lines+markers",
                name="Available",
                meta=INK,
                line=dict(color="#1c2433", width=2, dash="dash"),
                marker=dict(size=6, color="#1c2433"),
                hovertemplate=f"Available: %{{y:.2f}} months<br>%{{x|{hover_format}}}<extra></extra>",
            ))

    return figs

__all__ = [
    "Workpackage",
    "WorkPackages",
    "summarize_df",
    "check_milestones",
    "check_estimates",
    "workpackage_table",
    "format_months",
    "parse_estimate",
    "workpackages_over_estimate",
    "check_task_effort",
    "task_effort_table",
    "workpackages_over_task_effort",
    "workpackages_outside_milestone",
    "create_allocation_chart",
    "staffed",
    "merge_references",
    "NO_ALLOCATIONS",
]
