# Who gets the Berlin handoff?

Two matching routes share the same clock. Advance it by one second. Predict which receiver is eligible before opening each receipt.

From the repository root, use Python 3.10+ with the project's dependencies installed (see README).

Both examples use the shipped synthetic fixtures. On Windows, use `py -3` if `python` is unavailable; on Unix, `python3` also works.

## 1. 16:59:59 in Berlin

One second before the window closes.

```sh
python -m alertclock examples/team.yml --label team=payments --at 2026-03-30T14:59:59Z
```

<details><summary>Reveal the result</summary>

Both routes match team=payments. The weekday desk is inside its active window; the matching mute window holds back on-call.

```text
AlertClock | 2026-03-30T14:59:59+00:00 | route eligibility only
  route: labels matched
  route.routes[0]: labels matched
  route.routes[1]: labels matched
ELIGIBLE weekday-desk  @ route.routes[0]
    office-berlin: matches at 2026-03-30T16:59:59+02:00 [Europe/Berlin]; weekday=True, time=True
MUTED    on-call  @ route.routes[1]
    office-berlin: matches at 2026-03-30T16:59:59+02:00 [Europe/Berlin]; weekday=True, time=True
    matched mute windows: office-berlin
Does not predict delivery, check silences, or contact receivers.
```

Exit code: **0**.

</details>

## 2. 17:00:00 in Berlin

The clock advances one second.

```sh
python -m alertclock examples/team.yml --label team=payments --at 2026-03-30T15:00:00Z
```

<details><summary>Reveal the result</summary>

The end of the window is exclusive. The same labels now leave the weekday desk inactive and on-call eligible.

```text
AlertClock | 2026-03-30T15:00:00+00:00 | route eligibility only
  route: labels matched
  route.routes[0]: labels matched
  route.routes[1]: labels matched
INACTIVE weekday-desk  @ route.routes[0]
    office-berlin: does not match at 2026-03-30T17:00:00+02:00 [Europe/Berlin]; weekday=True, time=False
    outside all required active windows: office-berlin
ELIGIBLE on-call  @ route.routes[1]
    office-berlin: does not match at 2026-03-30T17:00:00+02:00 [Europe/Berlin]; weekday=True, time=False
Does not predict delivery, check silences, or contact receivers.
```

Exit code: **0**.

</details>

## What this does not prove

Eligibility is not delivery. Silences, inhibition and grouping still affect what actually gets sent.

## Try it on your own evidence

Use a synthetic routing rule first. Check both sides of a handoff using --expect-eligible before putting it in CI.

[View the first input](../examples/team.yml) · [Full CLI instructions](../README.md)
