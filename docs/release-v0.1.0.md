# Draft release: v0.1.0

AlertClock answers “which configured receiver is eligible on Monday after the clocks change?” without changing a server clock. Point it at a local YAML config, label set, and explicit timestamp. Inspect the whys in text or JSON, or assert the set of eligible receivers in CI.

**Try first:** run the two boundary cases in the repository README. You get weekday-desk just before 17:00 and on-call at 17:00 local time. The demo has no real notification endpoints.

**Schedule edge case:** omit a time or weekday filter to leave it unrestricted. Writing `times: []` or `weekdays: []` disables that window because no entry can match.

**Known limits:** this is not an alert-delivery predictor or full config checker. Regex matchers, calendar-date filters and host-local zones are intentionally rejected; see the compatibility contract. Install from the repository/wheel; do not assume a similarly named package on a registry is this project.

**Proposed repository description:** Explain Prometheus Alertmanager routing and time windows at any UTC instant. Offline CLI with daylight-saving tests and CI assertions.

**Suggested topics:** alertmanager, prometheus, sre, on-call, timezone, observability, python-cli.

**Maintainer checklist (before public release):**
- Check that the MIT LICENSE is included in the wheel.
- Review public owner, name, tracked files and CI. Verify the wheel in a clean environment.
- Tag the verified commit v0.1.0, attach the wheel to the release with its SHA-256, and link to the compatibility contract. No registry upload is required.
