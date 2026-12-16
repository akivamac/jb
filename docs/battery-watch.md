# Battery Watcher (`battery_watch.py`)

Date: 2026-12-16
Scope: Termux battery polling utility and its tests.

`battery_watch.py` polls `termux-battery-status` and records each observed
level change (and charging-state transitions) to a small TSV log with signed
drain/charge rates in percent per hour. It requires the `termux-api` package
and Termux:API app; a missing command, timeout, non-zero exit, invalid JSON, or
bad percentage returns a clear error on stderr with exit code `1` and does not
loop.

## Usage

```bash
python3 battery_watch.py                 # watch every 120s
python3 battery_watch.py --interval 60   # poll every 60s
python3 battery_watch.py --once          # print one snapshot, no log write
python3 battery_watch.py --poll-count 3  # watch for 3 polls, then exit
```

| Option | Default | Notes |
|---|---|---|
| `--interval` | `120` seconds | Must be positive |
| `--log` | `~/.battery_drain.log` | TSV path; parent directories are created |
| `--window-minutes` | `60` | Rolling rate window; must be positive |
| `--poll-count` | `0` | Stop after N polls; `0` runs until interrupted |
| `--once` | off | Print one snapshot and exit without writing the log; cannot combine with `--poll-count > 1` |
| `--battery-command` | `termux-battery-status` | Command run with a 10s timeout |

The raw JSON `percentage` is validated (`0..100`, finite number) and rounded
to an integer level. `status` defaults to `UNKNOWN`, `plugged` defaults to
`UNKNOWN`; charging is detected from status `CHARGING`/`FULL` or plugged
`PLUGGED_AC`/`PLUGGED_USB`/`PLUGGED_WIRELESS`. Optional temperature is parsed
as a finite float or omitted.

## Behavior and status lines

- The first sample logs a `start` record with level and state. Unchanged polls
  produce no record and no log output.
- A level change logs a `level_change` record with direction `drop`/`rise`,
  elapsed seconds, delta percent, and signed rate
  `delta_pct * 3600 / elapsed_s` (`-` = draining, `+` = charging/rising).
- While discharging, a rolling window (default 60 minutes) keeps one anchor
  point at/before the cutoff so sparse changes still produce
  `window_rate_pct_per_hour`; `overall_rate_pct_per_hour` is measured from the
  start of the current discharge regime. Charging level-change records report
  the segment rate but leave window and overall rates empty.
- A change between charging and discharging logs `charging_state_change`
  (`to_charging` or `to_discharging`) and resets the drain-rate baseline and
  rolling window; its segment/window/overall rates are empty.
- Console lines are human-readable, e.g.:

```text
Battery 80% | DISCHARGING UNPLUGGED 31.2C | watching every 120s | log /home/.../.battery_drain.log
Battery 80% -> 79% (drop -1%, 900s) | drain 4.00%/h | window -4.00%/h | overall -4.00%/h | DISCHARGING UNPLUGGED 31.2C
Battery 49% -> 49% | to_charging | CHARGING PLUGGED_AC 31.2C | rates reset
```

## Log format

`--log` is a tab-separated file, created with a header if missing/empty and
appended only when a record is emitted. Columns (`LOG_FIELDS`):

```text
timestamp  epoch  event  prev_level  level  direction  elapsed_s  delta_pct
rate_pct_per_hour  window_rate_pct_per_hour  overall_rate_pct_per_hour
status  plugged  temperature_c
```

`event` is `start`, `level_change`, or `charging_state_change`. Floats are
formatted with two decimals; empty cells represent `None` (for example rates
on start/charging transitions or missing temperature). Tabs/newlines inside
fields are flattened to spaces.

## Exit codes

- `0`: normal completion (including `--once` or `--poll-count` limit).
- `1`: battery command/status error (already printed to stderr).
- `130`: interrupted with Ctrl+C (`KeyboardInterrupt`).
- `2` (argparse): invalid option values such as non-positive interval/window,
  negative poll count, or `--once` combined with `--poll-count > 1`.

## Tests

`test_battery_watch.py` covers status normalization/charging detection, bad
input and command failures, drop/rise math, rolling-window pruning, charging
transitions resetting rates, TSV header/append behavior, `--poll-count`
sleeping/logging, `--once` without logging, and error exit without looping.

```bash
python3 -m unittest test_battery_watch.py
```
