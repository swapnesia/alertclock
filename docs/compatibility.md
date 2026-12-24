# Compatibility contract

Reference: Prometheus Alertmanager **v0.28.1**. AlertClock independently implements a deliberate subset; it neither runs Alertmanager nor loads your cluster's state. Consult the pinned [route construction/matching](https://github.com/prometheus/alertmanager/blob/v0.28.1/dispatch/route.go), [time interval implementation](https://github.com/prometheus/alertmanager/blob/v0.28.1/timeinterval/timeinterval.go), and [configuration guide](https://prometheus.io/docs/alerting/latest/configuration/). Newer Alertmanager releases may add or change behavior. Full-file validation belongs to a compatible upstream `amtool check-config CONFIG`.

## Routing, in order

1. Match labels against the current route. Every matcher must pass. An absent label compares as the empty string.
2. Visit matching children left to right. A matching child's `continue: true` permits further siblings. A time gate cannot turn an accepted label match into a reason to try the next sibling.
3. If no child matches, select the current route. The receiver name inherits down the tree. **Mute and active interval references do not inherit** in the target engine; only the selected route's own gates apply.
4. If any named mute interval matches, report **muted**. Otherwise if active intervals are specified and none match, report **inactive**. Otherwise report **eligible**. JSON preserves both reasons when both restrictions apply and retains separate routes sharing a receiver. The CI assertion compares the exact set of eligible receiver names, not the set of selected paths.

With `--compare-to`, the same model runs on both configs at a single instant with the same labels. It compares only their eligible receiver-name sets. Two different paths to the same eligible receiver still count as the same name; changes to paths, integrations and ignored config sections are not compared. Run the normal trace for each file to see why its receivers were selected.

## Inputs

| Evaluated | Accepted, never evaluated | Rejected rather than approximated |
| --- | --- | --- |
| Receiver names, nested routes, `continue`, string matchers `=` and `!=` | Receiver integrations, global settings, inhibition, templates, grouping and notification timings; their names appear in the report | Legacy `match`/`match_re`, RE2 regexes, escaped matcher strings, UTF-8 label names, compound/brace selectors, unknown routing fields |
| `time_intervals` and legacy top-level `mute_time_intervals`; named active/mute references | Silences, grouping state, cluster deduplication and delivery cannot be determined offline | Month, calendar day and year constraints, wrapping weekday ranges, overnight clock ranges, host-dependent `Local` |
| UTF-8 YAML/JSON; explicit IANA location (default UTC), canonical HH:MM ranges, weekday names and inclusive Sunday-first non-wrapping ranges | Values inside unevaluated sections are not validated. Do **not** use this to check config deployability. | Missing receiver/interval references, duplicates, YAML aliases/merge keys, non-string mapping keys, files over 2 MiB |

One matcher per YAML list item: `team="payments"`, `env!=dev`, or `severity=""`. Unquoted matcher values are restricted to letters, digits, underscores, dots, colons, slashes and hyphens. Quoted strings do not support escapes. The root requires an explicitly declared receiver and cannot use matchers, time gates or `continue: true`. To inherit a receiver, omit the child's `receiver` field. A named interval can contain multiple alternative windows. Inside a window its weekday and clock conditions must **both** hold; alternatives within a field are ORed. An empty window `{}` always matches; explicitly empty list of windows never matches.

Omit a filter to leave it unrestricted. An explicitly empty `times: []` or `weekdays: []` matches nothing, not everything.

Clock ranges are start-inclusive and end-exclusive; `24:00` is valid only as an end. Quote HH:MM strings (YAML 1.1 scalars may otherwise be parsed as integers). Split overnight windows at midnight and adjust weekdays. The local clock comes from Python's IANA time zone data; keep tzdata aligned with the deployment. A UTC offset in `--at` specifies the instant, **not** the window's time zone. During fall-back, two instants can have the same local clock; during spring-forward, nonexistent local times are never reached. Supply an offset, ideally UTC, when reproducing such cases.

## Validating results

```sh
python -m unittest discover -s tests -v
amtool check-config examples/team.yml
amtool config routes test --config.file=examples/team.yml team=payments
```

The upstream route command checks the two label-matched destinations; it does **not** independently prove the per-instant time verdicts. AlertClock tests cover the time phase with explicit UTC inputs and expected local-clock behavior. All included demo data are invented.

To run the additional differential test, point `AMTOOL` at a trusted v0.28.1 binary, then run the test suite. The test creates only synthetic configs in a temporary directory and compares ordered receiver names across three scenarios: two matching siblings with continuation, default fallback, and first match without continuation. For release testing on Linux amd64, the upstream tarball SHA-256 was `5ac7ab5e4b8ee5ce4d8fb0988f9cb275efcc3f181b4b408179fafee121693311`, as published in the [v0.28.1 release](https://github.com/prometheus/alertmanager/releases/tag/v0.28.1). This is not a full equivalence proof.
