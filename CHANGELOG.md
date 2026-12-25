# Changelog

## 0.2.1

- Text traces no longer abort when a receiver or time interval contains characters the terminal cannot print. Unsupported characters are escaped so the trace and CI exit codes stay available. UTF-8 output and JSON are unchanged.

## 0.2.0

- Add offline comparison of eligible receiver names across two configs at one instant for the same labels, with sorted gained and lost names in text and JSON.
- Add an opt-in CI gate, `--fail-on-change`. If either config is unsupported or invalid, do not report a partial comparison. Single-config output and assertions are unchanged.

## 0.1.1

- Failed receiver assertions now name the missing and unexpected eligible receivers on stderr. Routing, JSON output and exit codes are unchanged.

## 0.1.0

- Explain a matched child route's short-circuit: the JSON trace adds the number of later siblings not visited. Human output names the reason. Selection is unchanged.
- Report the line of an invalid explicitly typed YAML scalar, even inside an ignored receiver integration. Configuration values are withheld; bad input exits 2.

- Added offline per-instant route traces for a v0.28.1-compatible subset of Alertmanager configuration.
- Added active and mute window diagnostics with local IANA timestamp, hour and weekday checks.
- Added exact eligible-receiver assertions for CI and versioned JSON output.
- Added synthetic handoff fixture and tests for DST gaps/folds, minute boundaries, route ordering, inheritance, unsupported input and misuse of the CLI.
- Preserves the Alertmanager distinction between an omitted filter (unrestricted) and an empty `times` or `weekdays` list (never matches).
