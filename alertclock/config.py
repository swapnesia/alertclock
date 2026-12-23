"""Parse the explicitly supported slice of an Alertmanager v0.28.1 config."""
from dataclasses import dataclass
from pathlib import Path
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml


class InputError(ValueError):
    """A user-correctable error, safe to show without dumping config text."""


class Loader(yaml.SafeLoader):
    """Disallow duplicate keys and aliases, rather than ambiguously expanding them."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise InputError("YAML aliases are unsupported; supply expanded configuration")
        return super().compose_node(parent, index)

    def construct_object(self, node, deep=False):
        try:
            return super().construct_object(node, deep)
        except InputError:
            raise
        except (ValueError, TypeError, KeyError, AttributeError, IndexError, OverflowError):
            # Built-in scalar constructors do not all use PyYAML's marked errors.
            if not isinstance(node, yaml.nodes.ScalarNode):
                raise
            raise InputError(f"invalid YAML scalar at line {node.start_mark.line + 1}; configuration content withheld") from None

    def construct_mapping(self, node, deep=False):
        seen = set()
        for k, _ in node.value:
            if not isinstance(k, yaml.nodes.ScalarNode) or k.tag != "tag:yaml.org,2002:str":
                raise InputError("mapping keys must be plain strings; YAML merge keys are unsupported")
            if k.value in seen:
                raise InputError(f"duplicate YAML key at line {k.start_mark.line + 1}")
            seen.add(k.value)
        return super().construct_mapping(node, deep)


def fields(obj, allowed, path):
    if not isinstance(obj, dict):
        raise InputError(f"{path}: expected a mapping")
    extra = set(obj) - set(allowed)
    if extra:
        raise InputError(f"{path}: unsupported field {sorted(extra)[0]!r}; cannot safely simulate it")
    return obj


def array(obj, path):
    if not isinstance(obj, list):
        raise InputError(f"{path}: expected a list")
    return obj


def nonempty(obj, path):
    if not isinstance(obj, str) or not obj:
        raise InputError(f"{path}: expected a nonempty string")
    return obj


@dataclass(frozen=True)
class Window:
    tz: ZoneInfo
    days: frozenset[int] | None
    times: tuple[tuple[int, int], ...] | None

    def evaluate(self, instant):
        local = instant.astimezone(self.tz)
        minute = local.hour * 60 + local.minute
        # A missing filter does not constrain the interval; a present empty filter
        # has no range that can match. Match Alertmanager's nil vs empty slices.
        day_ok = self.days is None or (local.weekday() + 1) % 7 in self.days
        time_ok = self.times is None or any(a <= minute < b for a, b in self.times)
        return {"location": self.tz.key, "local": local.isoformat(), "weekday_ok": day_ok,
                "time_ok": time_ok, "matched": day_ok and time_ok}


DAYS = "sunday monday tuesday wednesday thursday friday saturday".split()
LABEL = r"[a-zA-Z_][a-zA-Z_0-9]*"
# No Go escapes, brace groups, regex, or quoting ambiguities in this subset.
MATCHER = re.compile(rf'({LABEL})\s*(!=|=)\s*(?:"([^"\\\x00-\x1f]*)"|([A-Za-z0-9_.:/-]+))')
CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d", re.ASCII)
MAX_BYTES = 2 * 1024 * 1024


def mins(s, end=False):
    if end and s == "24:00":
        return 1440
    if not isinstance(s, str) or not CLOCK.fullmatch(s):
        raise InputError("time windows require quoted HH:MM (24:00 allowed only at end)")
    h, m = map(int, s.split(":"))
    return 60 * h + m


def window(raw, path):
    fields(raw, ("location", "weekdays", "times"), path)
    loc = nonempty(raw.get("location", "UTC"), path + ".location")
    if loc in ("Local", "localtime", "posixrules") or loc.startswith(("posix/", "right/")):
        raise InputError(f"{path}: use an explicit IANA location, not a host-dependent location")
    try:
        tz = ZoneInfo(loc)
    except (ZoneInfoNotFoundError, ValueError):
        raise InputError(f"{path}: unknown timezone; install IANA tzdata or check the location") from None
    days = set()
    for value in array(raw.get("weekdays", []), path + ".weekdays"):
        parts = nonempty(value, path + ".weekdays").lower().split(":")
        if len(parts) > 2 or any(v not in DAYS for v in parts):
            raise InputError(f"{path}: weekdays must be names or name:name")
        a, b = DAYS.index(parts[0]), DAYS.index(parts[-1])
        if a > b:
            raise InputError(f"{path}: wrapping weekday ranges unsupported; split at Sunday")
        days.update(range(a, b + 1))
    times = []
    for t in array(raw.get("times", []), path + ".times"):
        fields(t, ("start_time", "end_time"), path + ".times")
        a, b = mins(t.get("start_time")), mins(t.get("end_time"), end=True)
        if b <= a:
            raise InputError(f"{path}: end must be after start; split overnight ranges into two windows")
        times.append((a, b))
    return Window(tz, frozenset(days) if "weekdays" in raw else None,
                  tuple(times) if "times" in raw else None)


@dataclass(frozen=True)
class Route:
    path: str
    receiver: str
    matchers: tuple
    mute: tuple
    active: tuple
    carry_on: bool
    children: tuple


def parse(text):
    try:
        doc = yaml.load(text, Loader=Loader)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = f" at line {mark.line + 1}" if mark else ""
        raise InputError(f"invalid YAML{line}; configuration content withheld") from None
    fields(doc, ("route", "receivers", "time_intervals", "mute_time_intervals", "templates", "global",
                 "inhibit_rules"), "config")
    ignored = [k for k in ("global", "templates", "inhibit_rules") if k in doc]
    receivers = set()
    for r in array(doc.get("receivers"), "receivers"):
        if not isinstance(r, dict):
            raise InputError("receivers: expected receiver mappings")
        name = nonempty(r.get("name"), "receiver.name")
        if name in receivers:
            raise InputError("duplicate receiver name")
        receivers.add(name)
        if set(r) - {"name"} and "receiver integrations" not in ignored:
            ignored.append("receiver integrations")
    intervals = {}
    for section in ("time_intervals", "mute_time_intervals"):
        for n, entry in enumerate(array(doc.get(section, []), section)):
            path = f"{section}[{n}]"
            fields(entry, ("name", "time_intervals"), path)
            name = nonempty(entry.get("name"), path + ".name")
            if name in intervals:
                raise InputError("duplicate time interval name")
            intervals[name] = tuple(window(w, f"{path}.time_intervals[{i}]")
                                    for i, w in enumerate(array(entry.get("time_intervals"), path)))

    def route(obj, path, inherited=None):
        fields(obj, ("receiver", "routes", "matchers", "continue", "mute_time_intervals",
                     "active_time_intervals", "group_by", "group_wait", "group_interval",
                     "repeat_interval"), path)
        for k in ("group_by", "group_wait", "group_interval", "repeat_interval"):
            if k in obj and k not in ignored:
                ignored.append(k)
        receiver = nonempty(obj.get("receiver", inherited), path + ".receiver")
        if receiver not in receivers:
            raise InputError(f"{path}: undefined receiver {receiver!r}")
        matchers = []
        for m in array(obj.get("matchers", []), path + ".matchers"):
            parsed = MATCHER.fullmatch(m.strip()) if isinstance(m, str) else None
            if not parsed:
                raise InputError(f"{path}: unsupported matcher; use one equality or inequality literal per list item")
            key, op, quoted, bare = parsed.groups()
            matchers.append((key, op, quoted if quoted is not None else bare))

        def names(field):
            values = array(obj.get(field, []), path + "." + field)
            if any(not isinstance(v, str) or v not in intervals for v in values):
                raise InputError(f"{path}.{field}: undefined or non-string interval name")
            return tuple(values)

        mute, active = names("mute_time_intervals"), names("active_time_intervals")
        carry_on = obj.get("continue", False)
        if not isinstance(carry_on, bool):
            raise InputError(f"{path}.continue must be a YAML boolean")
        if inherited is None and (matchers or mute or active or carry_on):
            raise InputError("root route cannot have matchers, active/mute intervals or continue: true")
        children = tuple(route(x, f"{path}.routes[{i}]", receiver)
                         for i, x in enumerate(array(obj.get("routes", []), path + ".routes")))
        return Route(path, receiver, tuple(matchers), mute, active, carry_on, children)

    return route(doc.get("route"), "route"), intervals, ignored


def load(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise InputError("configuration exceeds 2 MiB")
    try:
        return parse(raw.decode("utf-8"))
    except UnicodeError:
        raise InputError("configuration must be UTF-8") from None
    except RecursionError:
        raise InputError("configuration nesting is too deep") from None
