import re

import pandas as pd

from ._utils import smart_date_converter, warn

MILESTONE_FIELDS = ("date", "start", "end")
""" Fields of a project milestone that hold dates """

PROJECT_FIELDS = ("start", "end")
""" Fields of a project that hold dates """

RELATIVE_DATE = re.compile(r"\s*(?:(?P<ref>.+?)(?P<sep>[.:]))?(?P<field>date|start|end)"
                           r"(?:\s*(?P<sign>[+-])\s*(?P<n>\d+)\s*(?P<unit>day|week|month|year)s?)?\s*")
""" A date relative to another, e.g. M1.start + 6 months, Project Alpha:M1.date or Project Alpha:end - 2 weeks """

EXAMPLE = "'M1.start + 6 months'"
""" A relative date, for error messages """

def parse_relative(value) -> (re.Match | None):
    """
    Read a relative date

    A relative date names a date and optionally moves it by a number of days, weeks, months or years. The date is:

    - ``<milestone>.<field>``: a milestone of the same project, where field is date, start or end
    - ``<project>:<milestone>.<field>``: a milestone of another project
    - ``<project>:<field>``: the start or end of a project
    - ``<field>``: another field of the same item, e.g. ``start + 7 weeks`` for an end

    :param value: Value as given in the input
    :return: Match with ref, sep, field, sign, n and unit groups, or None if the value is not a relative date
    """

    return RELATIVE_DATE.fullmatch(value) if isinstance(value, str) else None

def offset(date : pd.Timestamp, match : re.Match) -> pd.Timestamp:
    """
    Move a date by the offset of a relative date, if it has one

    :param date: Date referred to
    :type date: pd.Timestamp
    :param match: Relative date, from parse_relative
    :type match: re.Match
    :return: The date moved by the offset
    :rtype: pd.Timestamp
    """

    if not match["unit"]:
        return date
    n = int(match["n"]) * (-1 if match["sign"] == "-" else 1)
    return date + pd.DateOffset(**{f"{match['unit']}s" : n})

class ProjectDates:
    """
    The dates of every project and of the milestones it gives, with relative dates followed to the date they mean

    A date can be relative to a date of any project, so the dates of all projects are resolved together.
    """

    def __init__(self, definitions : list[dict]) -> None:
        """
        Read and check the dates of the projects

        :param definitions: Project definitions
        :type definitions: list[dict]
        :return: None
        """

        self.raw = {}
        """ (project, milestone or None, field) to the date given: a date or a relative date """

        self.resolved = {}
        """ (project, milestone or None, field) to its date """

        self.milestones = {}
        """ Project to the names of the milestones it gives """

        for p in definitions:
            project = p["project"]
            self.milestones[project] = set()

            for k in PROJECT_FIELDS:
                self._read((project, None, k), p.get(k), f"project {project}", "'M1.date + 2 weeks'")

            for m in [m for m in p.get("milestones") or [] if isinstance(m, dict)]:
                name = m.get("milestone")
                where = self._where((project, name, None))
                if name in self.milestones[project]:
                    raise ValueError(f"{where} is given more than once")
                self.milestones[project].add(name)
                unexpected = sorted(set(m) - {"milestone", *MILESTONE_FIELDS})
                if unexpected:
                    raise ValueError(f"{where} has unexpected fields: {', '.join(unexpected)}. "
                                     f"Expected fields are: milestone, date or start and end")
                for k in MILESTONE_FIELDS:
                    self._read((project, name, k), m.get(k), where, EXAMPLE)
                given = {k for k in MILESTONE_FIELDS if (project, name, k) in self.raw}
                if given and given != {"date"} and given != {"start", "end"}:
                    raise ValueError(f"{where} must have either a date, or both a start and an end date")

    @staticmethod
    def _where(key : tuple) -> str:
        """ What a key is, for error messages """

        return f"project {key[0]}" if key[1] is None else f"milestone {key[1]} of project {key[0]}"

    def _read(self, key : tuple, value, where : str, example : str) -> None:
        """ Record the date given for a key, if any: a date or a relative date """

        value = smart_date_converter(value)
        if isinstance(value, str):
            match = parse_relative(value)
            if match is None:
                raise ValueError(f"{where} has {key[2]} {value!r}, which is not a date or a relative date such as {example}")
            self.raw[key] = match
        elif value is not None and pd.notna(value):
            self.raw[key] = pd.Timestamp(value)

    def target(self, match : re.Match, home : (str | None), where : str, own : (tuple | None) = None) -> tuple:
        """
        The key a relative date refers to

        :param match: Relative date, from parse_relative
        :type match: re.Match
        :param home: Project a milestone named without a project belongs to, or None if there is no such project
        :type home: str | None
        :param where: What gives the relative date, for error messages
        :type where: str
        :param own: Key of the item giving the relative date, which a field on its own refers to
        :type own: tuple | None
        :return: (project, milestone or None, field) holding the date referred to
        :rtype: tuple
        :raises ValueError: If it refers to something that is not defined or has no date
        """

        ref, field = match["ref"], match["field"]

        # A field on its own is another field of the same item
        if ref is None:
            project, milestone = own[0], own[1]
        # <project>:<field> is the start or end of a project
        elif match["sep"] == ":":
            if ref not in self.milestones:
                raise ValueError(f"{where} refers to {ref}:{field}, but {ref} is not a project")
            if field == "date":
                raise ValueError(f"{where} refers to {ref}:date, but a project has a start and an end, not a date")
            project, milestone = ref, None
        # <milestone>.<field> is a milestone of the same project
        elif home is not None and ref in self.milestones.get(home, ()):
            project, milestone = home, ref
        # <project>:<milestone>.<field> is a milestone of another project
        else:
            named = [p for p in self.milestones if ref.startswith(f"{p}:")]
            found = [p for p in named if ref[len(p) + 1:] in self.milestones[p]]
            if found:
                project = max(found, key=len)
                milestone = ref[len(project) + 1:]
            elif named:
                project = max(named, key=len)
                raise ValueError(f"{where} refers to {ref}, but {ref[len(project) + 1:]} is not a milestone of project {project}")
            elif home is None:
                raise ValueError(f"{where} refers to {ref} without naming its project. Name the project, "
                                 f"e.g. 'Project Alpha:{ref}.{field}'")
            else:
                raise ValueError(f"{where} refers to {ref}, which is not a milestone of the project")

        # When referenced, date and end are both the date a milestone is due, and the start of a single date
        # milestone is its date
        if milestone is None:
            key = (project, None, field)
        else:
            side = "start" if field == "start" else "end"
            key = next((k for k in ((project, milestone, side), (project, milestone, "date")) if k in self.raw), None)
        if key is None or key not in self.raw:
            name = f"{project}:{field}" if milestone is None else f"{ref or milestone}.{field}"
            raise ValueError(f"{where} refers to {name}, which has no date")
        return key

    def resolve(self, key : tuple, chain : tuple = ()) -> pd.Timestamp:
        """
        Date of a key, following relative dates

        :param key: (project, milestone or None, field)
        :type key: tuple
        :param chain: The keys being resolved, to catch dates that depend on themselves
        :type chain: tuple
        :return: The date
        :rtype: pd.Timestamp
        """

        if key in self.resolved:
            return self.resolved[key]
        value = self.raw[key]
        if isinstance(value, re.Match):
            where = self._where(key)
            if key in chain:
                raise ValueError(f"{where} has {'an end' if key[2] == 'end' else 'a ' + key[2]} that depends on itself")
            value = offset(self.resolve(self.target(value, key[0], where, own=key), (*chain, key)), value)
        self.resolved[key] = value
        return value

    def resolve_all(self, definitions : list[dict]) -> None:
        """
        Resolve every date and write the relative ones back to the project definitions, in place

        Milestone dates are written as YYYY-MM-DD and the start and end of a project as dates.

        :raises ValueError: If a milestone or a project ends before it starts

        :param definitions: The project definitions this was made from
        :type definitions: list[dict]
        :return: None
        """

        for key in self.raw:
            self.resolve(key)

        for p in definitions:
            project = p["project"]
            for k in PROJECT_FIELDS:
                if isinstance(self.raw.get((project, None, k)), re.Match):
                    p[k] = self.resolved[(project, None, k)]
            start, end = self.span(project)
            if start is not None and end is not None and end < start:
                raise ValueError(f"project {project} ends ({end:%Y-%m-%d}) before it starts ({start:%Y-%m-%d})")

            for m in [m for m in p.get("milestones") or [] if isinstance(m, dict)]:
                name = m.get("milestone")
                for k in MILESTONE_FIELDS:
                    if (project, name, k) in self.resolved:
                        m[k] = f"{self.resolved[(project, name, k)]:%Y-%m-%d}"
                if (project, name, "start") in self.resolved and self.resolved[(project, name, "end")] < self.resolved[(project, name, "start")]:
                    raise ValueError(f"milestone {name} of project {project} ends ({m['end']}) before it starts ({m['start']})")

    def lookup(self, match : re.Match, home : (str | None), where : str) -> pd.Timestamp:
        """
        The date a relative date outside the projects refers to, e.g. the start of an allocation

        :param match: Relative date, from parse_relative. It must name what it refers to
        :type match: re.Match
        :param home: Project a milestone named without a project belongs to, or None if there is no such project
        :type home: str | None
        :param where: What gives the relative date, for error messages
        :type where: str
        :return: The date, moved by the offset of the relative date
        :rtype: pd.Timestamp
        """

        return offset(self.resolve(self.target(match, home, where)), match)

    def defined(self, project : str) -> bool:
        """
        Whether a project is defined

        :param project: Name of the project
        :type project: str
        :return: True if there is a definition of the project
        :rtype: bool
        """

        return project in self.milestones

    def span(self, project : str) -> tuple:
        """
        Start and end of a project

        :param project: Name of the project
        :type project: str
        :return: (start, end), each None if the project does not give it or is not defined
        :rtype: tuple
        """

        return tuple(self.resolved.get((project, None, k)) for k in PROJECT_FIELDS)

    def check_within_projects(self) -> None:
        """
        Warn of milestones dated outside their project

        :return: None
        """

        for project in self.milestones:
            start, end = self.span(project)
            for name in sorted(self.milestones[project], key=str):
                dates = [self.resolved[(project, name, k)] for k in MILESTONE_FIELDS if (project, name, k) in self.resolved]
                if not dates:
                    continue
                where = f"milestone {name} of project {project}"
                if start is not None and min(dates) < start:
                    warn(f"{where} is dated {min(dates):%Y-%m-%d}, before the project starts ({start:%Y-%m-%d})")
                if end is not None and max(dates) > end:
                    warn(f"{where} is dated {max(dates):%Y-%m-%d}, after the project ends ({end:%Y-%m-%d})")

_state = {"dates" : ProjectDates([])}
""" The dates of the projects of the report being made """

def set_project_dates(dates : ProjectDates) -> None:
    """
    Record the dates of the projects, for the dates that are relative to them

    :param dates: Dates of every project
    :type dates: ProjectDates
    :return: None
    """

    _state["dates"] = dates

def project_dates() -> ProjectDates:
    """
    The dates of the projects of the report being made

    :return: ProjectDates
    """

    return _state["dates"]

__all__ = [
    "ProjectDates",
    "parse_relative",
    "offset",
    "set_project_dates",
    "project_dates",
]
