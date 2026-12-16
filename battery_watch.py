#!/usr/bin/env python3
"""Lightweight Termux battery watcher.

Polls `termux-battery-status` and records each observed 1%+ level change to a
small TSV log, including signed rate (%/hour; negative = draining, positive =
charging), rolling-window rate, and overall rate for the current discharge
regime. Charging transitions reset the drain-rate baseline.

Usage:
    python3 battery_watch.py                 # watch every 120s
    python3 battery_watch.py --interval 60   # poll every 60s
    python3 battery_watch.py --once          # print one snapshot, no log write
    python3 battery_watch.py --poll-count 3  # watch for 3 polls, then exit
"""

import argparse
import json
import math
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

DEFAULT_INTERVAL = 120.0
DEFAULT_WINDOW_MINUTES = 60.0
DEFAULT_LOG = Path.home() / ".battery_drain.log"
DEFAULT_COMMAND = "termux-battery-status"

LOG_FIELDS = [
    "timestamp",
    "epoch",
    "event",
    "prev_level",
    "level",
    "direction",
    "elapsed_s",
    "delta_pct",
    "rate_pct_per_hour",
    "window_rate_pct_per_hour",
    "overall_rate_pct_per_hour",
    "status",
    "plugged",
    "temperature_c",
]


class BatteryWatchError(Exception):
    """Expected, user-facing battery polling error."""


def read_battery_status(command=DEFAULT_COMMAND, timeout=10):
    """Run the battery command and return parsed JSON as a dict."""
    try:
        proc = subprocess.run(
            [command],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise BatteryWatchError(
            f"battery command not found: {command!r}. "
            "Install the Termux:API app and run: pkg install termux-api"
        ) from exc
    except subprocess.TimeoutExpired as exc:
        raise BatteryWatchError(
            f"battery command timed out after {timeout}s: {command!r}"
        ) from exc
    except OSError as exc:
        raise BatteryWatchError(f"could not run {command!r}: {exc}") from exc

    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        suffix = f": {detail}" if detail else ""
        raise BatteryWatchError(
            f"battery command failed (exit {proc.returncode}): {command!r}{suffix}"
        )

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise BatteryWatchError(
            f"battery command returned invalid JSON: {exc.msg}"
        ) from exc

    if not isinstance(data, dict):
        raise BatteryWatchError("battery command returned JSON that is not an object")
    return data


def parse_battery_status(raw):
    """Validate and normalize raw battery status JSON."""
    if not isinstance(raw, dict):
        raise BatteryWatchError("battery status is not a JSON object")
    if "percentage" not in raw:
        raise BatteryWatchError("battery status missing 'percentage' field")

    pct = raw["percentage"]
    if isinstance(pct, bool) or not isinstance(pct, (int, float)):
        raise BatteryWatchError(f"invalid battery percentage: {pct!r}")
    if not math.isfinite(pct) or pct < 0 or pct > 100:
        raise BatteryWatchError(f"battery percentage out of range: {pct!r}")

    status = str(raw.get("status") or "UNKNOWN")
    plugged = str(raw.get("plugged") or "UNKNOWN")

    temperature = raw.get("temperature")
    if temperature is None:
        temperature = None
    else:
        try:
            temperature = float(temperature)
            if not math.isfinite(temperature):
                temperature = None
        except (TypeError, ValueError):
            temperature = None

    status_u = status.upper()
    plugged_u = plugged.upper()
    charging = (
        status_u in ("CHARGING", "FULL")
        or plugged_u in ("PLUGGED_AC", "PLUGGED_USB", "PLUGGED_WIRELESS")
    )

    return {
        "level": int(round(float(pct))),
        "status": status,
        "plugged": plugged,
        "temperature": temperature,
        "charging": charging,
    }


def format_snapshot(status):
    temp = status["temperature"]
    temp_text = f" {temp:.1f}C" if temp is not None else ""
    return (
        f"Battery {status['level']}% | {status['status']} "
        f"{status['plugged']}{temp_text}"
    )


class BatteryWatcher:
    """Stateful detector for level changes, drain rates, and charge regimes."""

    def __init__(self, window_minutes=DEFAULT_WINDOW_MINUTES):
        if window_minutes <= 0:
            raise ValueError("window_minutes must be positive")
        self.window_seconds = float(window_minutes) * 60.0
        self.last_level = None
        self.last_level_time = None
        self.charging = None
        self.regime_start = None
        self.window = []

    def observe(self, status, now):
        """Process one normalized status sample; return a record or None."""
        level = status["level"]
        charging = status["charging"]

        if self.last_level is None:
            self.last_level = level
            self.last_level_time = now
            self.charging = charging
            self.regime_start = (level, now)
            self.window = [(level, now)]
            return self._record(
                now,
                event="start",
                prev_level=None,
                level=level,
                direction="start",
                elapsed_s=0.0,
                delta_pct=0,
                rate=None,
                window_rate=None,
                overall_rate=None,
                status=status,
            )

        prev_level = self.last_level
        prev_time = self.last_level_time

        if charging != self.charging:
            elapsed = now - prev_time
            delta = level - prev_level
            direction = "to_charging" if charging else "to_discharging"
            self.charging = charging
            self.regime_start = (level, now)
            self.window = [(level, now)]
            self.last_level = level
            self.last_level_time = now
            return self._record(
                now,
                event="charging_state_change",
                prev_level=prev_level,
                level=level,
                direction=direction,
                elapsed_s=elapsed,
                delta_pct=delta,
                rate=None,
                window_rate=None,
                overall_rate=None,
                status=status,
            )

        if level == prev_level:
            return None

        elapsed = now - prev_time
        delta = level - prev_level
        direction = "drop" if delta < 0 else "rise"
        rate = (delta * 3600.0 / elapsed) if elapsed > 0 else None
        window_rate = None
        overall_rate = None

        if not charging:
            self.window.append((level, now))
            cutoff = now - self.window_seconds
            # Keep one anchor point at/before the cutoff so sparse changes can
            # still produce a rolling rate.
            while len(self.window) > 2 and self.window[1][1] <= cutoff:
                self.window.pop(0)

            start_level, start_time = self.window[0]
            if now > start_time:
                window_rate = (level - start_level) * 3600.0 / (now - start_time)

            if self.regime_start is not None:
                regime_level, regime_time = self.regime_start
                if now > regime_time:
                    overall_rate = (
                        (level - regime_level) * 3600.0 / (now - regime_time)
                    )

        self.last_level = level
        self.last_level_time = now
        return self._record(
            now,
            event="level_change",
            prev_level=prev_level,
            level=level,
            direction=direction,
            elapsed_s=elapsed,
            delta_pct=delta,
            rate=rate,
            window_rate=window_rate,
            overall_rate=overall_rate,
            status=status,
        )

    @staticmethod
    def _record(
        now,
        *,
        event,
        prev_level,
        level,
        direction,
        elapsed_s,
        delta_pct,
        rate,
        window_rate,
        overall_rate,
        status,
    ):
        return {
            "timestamp": datetime.fromtimestamp(now).astimezone().isoformat(
                timespec="seconds"
            ),
            "epoch": now,
            "event": event,
            "prev_level": prev_level,
            "level": level,
            "direction": direction,
            "elapsed_s": elapsed_s,
            "delta_pct": delta_pct,
            "rate_pct_per_hour": rate,
            "window_rate_pct_per_hour": window_rate,
            "overall_rate_pct_per_hour": overall_rate,
            "status": status["status"],
            "plugged": status["plugged"],
            "temperature_c": status["temperature"],
        }


def _format_cell(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value).replace("\t", " ").replace("\n", " ").replace("\r", " ")


def append_record(log_path, record):
    """Append one TSV record to log_path, writing a header if needed."""
    path = Path(log_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    needs_header = not path.exists() or path.stat().st_size == 0
    line = "\t".join(_format_cell(record.get(field)) for field in LOG_FIELDS)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        if needs_header:
            fh.write("\t".join(LOG_FIELDS) + "\n")
        fh.write(line + "\n")
    return path


def _format_rate(value):
    if value is None:
        return "n/a"
    return f"{value:+.2f}%/h"


def format_record(record, interval=None, log_path=None):
    """Build a concise human-readable status line for a logged record."""
    status_bits = f"{record['status']} {record['plugged']}"
    if record["temperature_c"] is not None:
        status_bits += f" {record['temperature_c']:.1f}C"

    if record["event"] == "start":
        suffix = ""
        if interval is not None:
            suffix += f" | watching every {interval:g}s"
        if log_path is not None:
            suffix += f" | log {log_path}"
        return f"{format_snapshot({'level': record['level'], 'status': record['status'], 'plugged': record['plugged'], 'temperature': record['temperature_c']})}{suffix}"

    if record["event"] == "charging_state_change":
        return (
            f"Battery {record['prev_level']}% -> {record['level']}% | "
            f"{record['direction']} | {status_bits} | rates reset"
        )

    prev_level = record["prev_level"]
    level = record["level"]
    elapsed = record["elapsed_s"]
    delta = record["delta_pct"]
    rate = record["rate_pct_per_hour"]
    window_rate = record["window_rate_pct_per_hour"]
    overall_rate = record["overall_rate_pct_per_hour"]
    direction = record["direction"]

    if direction == "drop" and record["status"].upper() != "CHARGING":
        rate_text = f"drain {abs(rate):.2f}%/h" if rate is not None else "drain n/a"
    else:
        label = "charge" if rate is not None and rate > 0 else "change"
        rate_text = f"{label} {_format_rate(rate)}"

    parts = [
        f"Battery {prev_level}% -> {level}% ({direction} {delta:+d}%, {elapsed:.0f}s)",
        rate_text,
    ]
    if window_rate is not None:
        parts.append(f"window {window_rate:+.2f}%/h")
    if overall_rate is not None:
        parts.append(f"overall {overall_rate:+.2f}%/h")
    parts.append(status_bits)
    return " | ".join(parts)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Watch Termux battery level and record drain speed at 1%% changes."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL,
        help=f"poll interval in seconds (default: {DEFAULT_INTERVAL:g})",
    )
    parser.add_argument(
        "--log",
        default=str(DEFAULT_LOG),
        help=f"TSV log path (default: {DEFAULT_LOG})",
    )
    parser.add_argument(
        "--window-minutes",
        type=float,
        default=DEFAULT_WINDOW_MINUTES,
        help=f"rolling drain-rate window in minutes (default: {DEFAULT_WINDOW_MINUTES:g})",
    )
    parser.add_argument(
        "--poll-count",
        type=int,
        default=0,
        help="stop after N polls (default: 0 = run until interrupted)",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="poll once, print snapshot, and exit without writing the log",
    )
    parser.add_argument(
        "--battery-command",
        default=DEFAULT_COMMAND,
        help=f"battery status command (default: {DEFAULT_COMMAND})",
    )
    return parser


def main(
    argv=None,
    *,
    read_status=read_battery_status,
    clock=time.time,
    sleep=time.sleep,
    stdout=None,
    stderr=None,
):
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.interval <= 0:
        parser.error("--interval must be positive")
    if args.window_minutes <= 0:
        parser.error("--window-minutes must be positive")
    if args.poll_count < 0:
        parser.error("--poll-count cannot be negative")
    if args.once and args.poll_count > 1:
        parser.error("--once cannot be combined with --poll-count > 1")

    watcher = BatteryWatcher(window_minutes=args.window_minutes)
    max_polls = 1 if args.once else (args.poll_count or None)
    polls = 0

    try:
        while True:
            try:
                raw = read_status(args.battery_command)
                status = parse_battery_status(raw)
            except BatteryWatchError as exc:
                print(f"battery_watch: {exc}", file=stderr)
                return 1

            now = clock()
            if args.once:
                print(format_snapshot(status), file=stdout)
                return 0

            record = watcher.observe(status, now)
            if record is not None:
                log_path = append_record(args.log, record)
                print(
                    format_record(record, interval=args.interval, log_path=log_path),
                    file=stdout,
                )

            polls += 1
            if max_polls is not None and polls >= max_polls:
                return 0
            sleep(args.interval)
    except KeyboardInterrupt:
        print("battery_watch: interrupted", file=stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
