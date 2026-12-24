# AlertClock

<picture><source media="(prefers-reduced-motion: reduce)" srcset="docs/media/alert-clock-still.png"><img src="docs/media/alert-clock-motion.svg" width="580" alt="AlertClock: the cursor crosses 17:00 in Berlin, switching which receiver is eligible."></picture>

[Read this example step by step](docs/walkthrough.md) · [Animated GIF](docs/media/alert-clock.gif) · [Still image](docs/media/alert-clock-still.png)

**Which Alertmanager receiver is eligible at this instant, and why?** Check the weekend handoff or the Monday after a daylight-saving change without changing a system clock, contacting a cluster, or paging anyone.

**[Walk through two cases: Who gets the Berlin handoff?](docs/walkthrough.md)** Predict each result, then reveal the real CLI output. For the offline browser version, open `docs/index.html` from the downloaded project.

```text
labels + timestamp
      |
      v
 routing tree --> Berlin, Mon-Fri 09:00-17:00
      |                   |
      +--> weekday-desk   + inside  : eligible
      |                   + outside : inactive
      +--> on-call        + inside  : muted
                          + outside : eligible
```

## Try it

From the repository root, in Python 3.10+:

```sh
python -m venv .venv
. .venv/bin/activate       # PowerShell: .venv\Scripts\Activate.ps1
python -m pip install .
alertclock examples/team.yml --label team=payments --at 2026-03-30T08:00:00Z
```

Both sibling routes match the label. At 10:00 in Berlin on that Monday, **weekday-desk is eligible; on-call is muted**. At 17:00 sharp, this reverses. Check both sides of that boundary in CI:

```sh
alertclock examples/team.yml --label team=payments --at 2026-03-30T14:59:59Z --expect-eligible weekday-desk
alertclock examples/team.yml --label team=payments --at 2026-03-30T15:00:00Z --expect-eligible on-call
```

With PyYAML 6 and IANA time zone data already installed, substitute `python -m alertclock` for `alertclock` directly from checkout. Use `--format json` for the visited route paths, timestamp in every evaluated window, active/mute decisions, and per-route status. Add `--expect-none` to assert zero eligible routes; repeat `--expect-eligible` to check the exact set of eligible receiver names. Exit codes: **0** explained/passed, **1** expectation mismatch, **2** unsupported/invalid input or usage.

A failed expectation lists the missing and unexpected eligible receivers on stderr. For example, expecting `on-call` during the weekday handoff above gives:

```text
alertclock: eligible receiver set differs from expectation
  missing: ["on-call"]
  unexpected: ["weekday-desk"]
```

The route trace stays on stdout, including when you use `--format json`.

## Compare a proposed config

Compare two local configs at the same instant for the same alert labels. The proposed example keeps the daytime desk but renames the after-hours receiver:

```sh
alertclock examples/team.yml --compare-to examples/team-proposed.yml \
  --label team=payments --at 2026-03-30T15:00:00Z
```

At the 17:00 Berlin handoff this reports `Gained: ["payments-on-call"]` and `Lost: ["on-call"]`. Run it one second earlier to see both configs still reach `weekday-desk`.

Use `--fail-on-change` in CI to return **1** on any gained or lost receiver. Without it, a successfully generated comparison returns **0** even when the set differs. If either config is invalid or unsupported, it returns **2**, with no comparison on stdout. The failure diagnostic goes to stderr; the comparison, if available, stays on stdout.

With `--format json`, comparison output has `mode: "compare"` and schema version 1; `before_eligible`, `after_eligible`, `gained`, and `lost` are sorted name arrays without duplicates. It also reports `changed` and which sections or fields were ignored in each config. Use the original single-config command for per-route traces and `--expect-eligible` / `--expect-none`; the assertion flags cannot be combined with comparison.

An unchanged set does **not** mean the configs are equivalent. Only receiver names eligible at the supplied instant are compared, not route paths, other labels or times, inhibition, silences, receiver integrations, or notification delivery.

## What it explains (and what it doesn't)

The [upstream time-travel request](https://github.com/prometheus/alertmanager/issues/3889) inspired this independent tool. The reference baseline is a **documented subset of v0.28.1**, not a claim of full compatibility with all versions. No Prometheus affiliation. The [compatibility contract](docs/compatibility.md) spells out exactly what we evaluate, deliberately ignore, or refuse. Run your matching version of `amtool check-config` separately to validate the complete config.

Eligibility is **not delivery**. A muted first matching sibling still stops later siblings unless that sibling uses `continue: true`. Dynamic silences, inhibition, notification grouping/delays, retrying and HA deduplication are outside the model. The script never sends a notification, reads endpoint credentials from other files, or makes a network request.

## Development

```sh
python -m unittest discover -s tests -v
```

The included config is synthetic. Do not paste production configs, tokens, or sensitive labels into issues. See [release notes](docs/release-v0.1.0.md).
