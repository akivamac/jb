#!/usr/bin/env python3
"""Lightweight Termux resource watcher.

Polls /proc/meminfo, /proc/stat CPU jiffies, and the top memory processes from
ps, warning before RAM/swap/CPU pressure can crash Termux. On Android builds
where /proc/stat is unreadable, CPU usage falls back to summing per-process
/proc/<pid>/task/<tid>/stat jiffies (still no /proc/loadavg).

Usage:
    python3 resource_watch.py                 # watch every 20s
    python3 resource_watch.py --once          # print one snapshot, no log write
    python3 resource_watch.py --exit-on-warning
    python3 resource_watch.py --no-log --poll-count 3
"""

import argparse
import glob
import json
import os
import shlex
import subprocess
import sys
import time
from collections import namedtuple
from datetime import datetime
from pathlib import Path

DEFAULT_INTERVAL = 20.0
DEFAULT_WARN_AVAILABLE_PCT = 10.0
DEFAULT_CRIT_AVAILABLE_PCT = 5.0
DEFAULT_WARN_AVAILABLE_MB = 600.0
DEFAULT_CRIT_AVAILABLE_MB = 300.0
DEFAULT_WARN_SWAP_FREE_PCT = 10.0
DEFAULT_WARN_CPU_PCT = 95.0
DEFAULT_LOG = Path.home() / ".resource_watch.log"
DEFAULT_NOTIFY_COMMAND = "termux-notification"
DEFAULT_TOP_LIMIT = 3
DEFAULT_PS_COMMAND = "ps -eo pid=,rss=,comm= --sort=-rss"
CPU_PROBE_DELAY = 0.2

LOG_FIELDS = [
    "timestamp",
    "epoch",
    "level",
    "ram_total_mb",
    "ram_available_mb",
    "ram_available_pct",
    "swap_total_mb",
    "swap_used_mb",
    "swap_free_mb",
    "swap_free_pct",
    "cpu_pct",
    "cpu_source",
    "top_processes",
    "reasons",
]

CpuTimes = namedtuple("CpuTimes", "total idle source kind")

# Exit codes: 1 = read/config error, 2 = warning, 3 = critical.
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_WARNING = 2
EXIT_CRITICAL = 3


class ResourceWatchError(Exception):
    """Expected, user-facing resource polling error."""


def parse_meminfo(text):
    """Parse /proc/meminfo text into RAM/swap metrics."""
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) < 2 or not parts[0].endswith(":"):
            raise ResourceWatchError(f"malformed /proc/meminfo line: {line!r}")
        key = parts[0][:-1]
        try:
            values[key] = int(parts[1])
        except ValueError as exc:
            raise ResourceWatchError(
                f"non-numeric /proc/meminfo value for {key}: {parts[1]!r}"
            ) from exc

    required = ("MemTotal", "MemAvailable", "SwapTotal", "SwapFree")
    missing = [key for key in required if key not in values]
    if missing:
        raise ResourceWatchError(
            "/proc/meminfo missing required field(s): " + ", ".join(missing)
        )

    total_kb = values["MemTotal"]
    if total_kb <= 0:
        raise ResourceWatchError(f"invalid MemTotal: {total_kb}")
    avail_kb = max(0, min(values["MemAvailable"], total_kb))
    swap_total_kb = max(0, values["SwapTotal"])
    swap_free_kb = max(0, min(values["SwapFree"], swap_total_kb))
    swap_used_kb = swap_total_kb - swap_free_kb

    total_mb = total_kb / 1024.0
    avail_mb = avail_kb / 1024.0
    swap_total_mb = swap_total_kb / 1024.0
    swap_free_mb = swap_free_kb / 1024.0
    swap_used_mb = swap_used_kb / 1024.0
    swap_free_pct = (
        (100.0 * swap_free_kb / swap_total_kb) if swap_total_kb > 0 else None
    )

    return {
        "ram_total_kb": total_kb,
        "ram_available_kb": avail_kb,
        "ram_total_mb": total_mb,
        "ram_available_mb": avail_mb,
        "ram_available_pct": 100.0 * avail_kb / total_kb,
        "swap_total_kb": swap_total_kb,
        "swap_free_kb": swap_free_kb,
        "swap_used_kb": swap_used_kb,
        "swap_total_mb": swap_total_mb,
        "swap_used_mb": swap_used_mb,
        "swap_free_mb": swap_free_mb,
        "swap_free_pct": swap_free_pct,
    }


def read_meminfo(path="/proc/meminfo"):
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ResourceWatchError(f"could not read {path}: {exc}") from exc
    return parse_meminfo(text)


def parse_proc_stat(text):
    """Return (total_jiffies, idle_jiffies, source) from /proc/stat text."""
    for line in text.splitlines():
        if line.startswith("cpu "):
            parts = line.split()[1:]
            if len(parts) < 4:
                raise ResourceWatchError(
                    f"malformed /proc/stat cpu line: {line!r}"
                )
            try:
                vals = [int(p) for p in parts[:8]]
            except ValueError as exc:
                raise ResourceWatchError(
                    f"non-numeric /proc/stat cpu line: {line!r}"
                ) from exc
            # Fields: user nice system idle iowait irq softirq steal [guest...]
            total = float(sum(vals))
            idle = float(vals[3] + (vals[4] if len(vals) > 4 else 0))
            return total, idle
    raise ResourceWatchError("/proc/stat has no aggregate 'cpu' line")


def _parse_task_stat_jiffies(text):
    rparen = text.rfind(")")
    if rparen < 0:
        return None
    fields = text[rparen + 2 :].split()
    if len(fields) < 13:
        return None
    try:
        return int(fields[11]) + int(fields[12])  # utime + stime
    except ValueError:
        return None


def _cpu_count():
    try:
        text = Path("/proc/cpuinfo").read_text(encoding="utf-8")
        count = sum(1 for line in text.splitlines() if line.startswith("processor"))
        if count > 0:
            return count
    except OSError:
        pass
    return os.cpu_count() or 1


def _clock_ticks():
    try:
        return max(1, int(os.sysconf("SC_CLK_TCK")))
    except (AttributeError, OSError, ValueError):
        return 100


def _read_pid_cpu_jiffies():
    """Fallback busy jiffies: sum utime+stime across visible task stats."""
    total = 0
    found = 0
    for path in glob.glob("/proc/[0-9]*/task/[0-9]*/stat"):
        try:
            text = Path(path).read_text(encoding="utf-8")
        except OSError:
            continue
        jiffies = _parse_task_stat_jiffies(text)
        if jiffies is None:
            continue
        total += jiffies
        found += 1
    if not found:
        return None
    return total


def read_cpu_times(path="/proc/stat"):
    """Read CPU jiffies, falling back to per-task stats if /proc/stat is denied."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        if str(path) == "/proc/stat" and isinstance(exc, PermissionError):
            busy = _read_pid_cpu_jiffies()
            if busy is not None:
                return CpuTimes(
                    total=float(busy),
                    idle=0.0,
                    source="proc-pids",
                    kind="pids",
                )
            raise ResourceWatchError(
                f"could not read /proc/stat ({exc}); "
                "per-process stats also unreadable"
            ) from exc
        raise ResourceWatchError(f"could not read {path}: {exc}") from exc
    total, idle = parse_proc_stat(text)
    return CpuTimes(total=total, idle=idle, source=str(path), kind="stat")


def parse_ps_output(text, limit=DEFAULT_TOP_LIMIT):
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) < 3:
            raise ResourceWatchError(f"malformed ps row: {line!r}")
        try:
            pid = int(parts[0])
            rss_kb = int(parts[1])
        except ValueError as exc:
            raise ResourceWatchError(f"malformed ps row: {line!r}") from exc
        comm = parts[2]
        if "/" in comm:
            comm = comm.rsplit("/", 1)[-1]
        rows.append(
            {
                "pid": pid,
                "comm": comm,
                "rss_kb": rss_kb,
                "rss_mb": rss_kb / 1024.0,
            }
        )
    rows.sort(key=lambda r: r["rss_kb"], reverse=True)
    if not rows:
        raise ResourceWatchError("ps returned no process rows")
    return rows[:limit]


def read_top_processes(command=DEFAULT_PS_COMMAND, limit=DEFAULT_TOP_LIMIT, timeout=5):
    try:
        proc = subprocess.run(
            shlex.split(command),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ResourceWatchError(f"ps command not found: {command!r}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ResourceWatchError(f"ps command timed out after {timeout}s") from exc
    except OSError as exc:
        raise ResourceWatchError(f"could not run ps command: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        suffix = f": {detail}" if detail else ""
        raise ResourceWatchError(
            f"ps command failed (exit {proc.returncode}){suffix}"
        )
    return parse_ps_output(proc.stdout, limit=limit)


def _format_cell(value):
    if value is None:
        return ""
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value).replace("\t", " ").replace("\n", " ").replace("\r", " ")


def append_record(log_path, record):
    """Append one compact JSONL record to log_path."""
    path = Path(log_path).expanduser()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {field: record.get(field) for field in LOG_FIELDS}
    line = json.dumps(payload, separators=(",", ":"))
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line + "\n")
    return path


def send_termux_notification(
    level, record, command=DEFAULT_NOTIFY_COMMAND, timeout=5
):
    """Send an Android notification via Termux API (best effort)."""
    if not command:
        raise ResourceWatchError("notification command is empty")
    crit = level == "critical"
    title = "Termux resource CRITICAL" if crit else "Termux resource warning"
    reasons = "; ".join(record.get("reasons") or ["threshold triggered"])
    swap_pct = record.get("swap_free_pct")
    swap_text = f"{swap_pct:.1f}%" if swap_pct is not None else "n/a"
    top_text = ", ".join(record.get("top_processes") or [])
    content = (
        f"{reasons} | RAM avail {record['ram_available_mb']:.0f}MB "
        f"({record['ram_available_pct']:.1f}%) | swap free {swap_text}"
        + (f" | top: {top_text}" if top_text else "")
    )
    cmd = [
        command,
        "--title",
        title,
        "--content",
        content,
        "--priority",
        "max" if crit else "high",
        "--id",
        "resource-watch",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise ResourceWatchError(f"notification command not found: {command!r}") from exc
    except subprocess.TimeoutExpired as exc:
        raise ResourceWatchError(
            f"notification command timed out after {timeout}s"
        ) from exc
    except OSError as exc:
        raise ResourceWatchError(f"could not send notification: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        suffix = f": {detail}" if detail else ""
        raise ResourceWatchError(
            f"notification command failed (exit {proc.returncode}){suffix}"
        )
    return True


class ResourceWatcher:
    """Stateful evaluator for memory/swap/CPU thresholds."""

    def __init__(
        self,
        *,
        warn_available_pct=DEFAULT_WARN_AVAILABLE_PCT,
        crit_available_pct=DEFAULT_CRIT_AVAILABLE_PCT,
        warn_available_mb=DEFAULT_WARN_AVAILABLE_MB,
        crit_available_mb=DEFAULT_CRIT_AVAILABLE_MB,
        warn_swap_free_pct=DEFAULT_WARN_SWAP_FREE_PCT,
        warn_cpu_pct=DEFAULT_WARN_CPU_PCT,
        hz=None,
        cpu_count=None,
    ):
        self.warn_available_pct = float(warn_available_pct)
        self.crit_available_pct = float(crit_available_pct)
        self.warn_available_mb = float(warn_available_mb)
        self.crit_available_mb = float(crit_available_mb)
        self.warn_swap_free_pct = float(warn_swap_free_pct)
        self.warn_cpu_pct = float(warn_cpu_pct)
        self.hz = float(hz if hz is not None else _clock_ticks())
        self.cpu_count = int(cpu_count if cpu_count is not None else _cpu_count())
        self._prev_cpu = None

    def prime_cpu(self, cpu_times, now):
        self._prev_cpu = (cpu_times, now)

    def _cpu_pct(self, cpu_times, now):
        prev = self._prev_cpu
        self._prev_cpu = (cpu_times, now)
        if prev is None:
            return None, cpu_times.source
        prev_times, prev_now = prev
        if prev_times.kind != cpu_times.kind:
            return None, cpu_times.source
        elapsed = now - prev_now
        if cpu_times.kind == "stat":
            dtotal = cpu_times.total - prev_times.total
            didle = cpu_times.idle - prev_times.idle
            if dtotal <= 0:
                return None, cpu_times.source
            pct = 100.0 * (dtotal - didle) / dtotal
        else:
            # Per-task fallback: busy jiffies over wall time * ticks * CPUs.
            if elapsed <= 0:
                return None, cpu_times.source
            dbusy = cpu_times.total - prev_times.total
            if dbusy < 0:
                return None, cpu_times.source
            pct = 100.0 * dbusy / (elapsed * self.hz * self.cpu_count)
        return max(0.0, min(100.0, pct)), cpu_times.source

    def observe(self, meminfo, cpu_times, top_procs, now):
        cpu_pct, cpu_source = self._cpu_pct(cpu_times, now)

        crit_codes = []
        crit_reasons = []
        warn_codes = []
        warn_reasons = []

        avail_pct = meminfo["ram_available_pct"]
        avail_mb = meminfo["ram_available_mb"]

        if avail_pct < self.crit_available_pct:
            crit_codes.append("ram_pct_crit")
            crit_reasons.append(
                f"RAM available {avail_pct:.1f}% < crit {self.crit_available_pct:g}%"
            )
        if avail_mb < self.crit_available_mb:
            crit_codes.append("ram_mb_crit")
            crit_reasons.append(
                f"RAM available {avail_mb:.0f}MB < crit {self.crit_available_mb:g}MB"
            )
        if avail_pct < self.warn_available_pct:
            warn_codes.append("ram_pct_warn")
            warn_reasons.append(
                f"RAM available {avail_pct:.1f}% < warn {self.warn_available_pct:g}%"
            )
        if avail_mb < self.warn_available_mb:
            warn_codes.append("ram_mb_warn")
            warn_reasons.append(
                f"RAM available {avail_mb:.0f}MB < warn {self.warn_available_mb:g}MB"
            )

        reasons = []
        codes = []
        if crit_codes:
            reasons.extend(crit_reasons)
            codes.extend(crit_codes)
        else:
            reasons.extend(warn_reasons)
            codes.extend(warn_codes)

        swap_free_pct = meminfo["swap_free_pct"]
        if (
            swap_free_pct is not None
            and swap_free_pct < self.warn_swap_free_pct
        ):
            codes.append("swap_free_warn")
            reasons.append(
                f"swap free {swap_free_pct:.1f}% < warn {self.warn_swap_free_pct:g}%"
            )

        if cpu_pct is not None and cpu_pct >= self.warn_cpu_pct:
            codes.append("cpu_warn")
            reasons.append(
                f"CPU {cpu_pct:.1f}% >= warn {self.warn_cpu_pct:g}%"
            )

        if crit_codes:
            level = "critical"
        elif codes:
            level = "warning"
        else:
            level = "ok"

        obs = {
            "timestamp": datetime.fromtimestamp(now).astimezone().isoformat(
                timespec="seconds"
            ),
            "epoch": now,
            "level": level,
            "ram_total_mb": round(meminfo["ram_total_mb"], 1),
            "ram_available_mb": round(avail_mb, 1),
            "ram_available_pct": round(avail_pct, 1),
            "swap_total_mb": round(meminfo["swap_total_mb"], 1),
            "swap_used_mb": round(meminfo["swap_used_mb"], 1),
            "swap_free_mb": round(meminfo["swap_free_mb"], 1),
            "swap_free_pct": (
                round(swap_free_pct, 1) if swap_free_pct is not None else None
            ),
            "cpu_pct": round(cpu_pct, 1) if cpu_pct is not None else None,
            "cpu_source": cpu_source,
            "top_processes": [
                f"{row['comm']} {row['rss_mb']:.0f}MB" for row in top_procs
            ],
            "reasons": reasons,
            "reason_codes": sorted(set(codes)),
        }
        return obs


def format_status(obs, *, interval=None, log_path=None):
    level_tag = {
        "ok": "OK",
        "warning": "WARN",
        "critical": "CRIT",
    }[obs["level"]]
    cpu_text = f"{obs['cpu_pct']:.1f}%" if obs["cpu_pct"] is not None else "n/a"
    if obs["swap_free_pct"] is not None:
        swap_text = (
            f"{obs['swap_used_mb']:.0f}/{obs['swap_total_mb']:.0f}MB used, "
            f"free {obs['swap_free_mb']:.0f}MB ({obs['swap_free_pct']:.1f}%)"
        )
    else:
        swap_text = "none"
    top_text = ", ".join(obs["top_processes"]) if obs["top_processes"] else "n/a"
    line = (
        f"[{level_tag}] RAM avail {obs['ram_available_mb']:.0f}MB/"
        f"{obs['ram_total_mb']:.0f}MB ({obs['ram_available_pct']:.1f}%) | "
        f"Swap {swap_text} | CPU {cpu_text} | top: {top_text}"
    )
    if obs["reasons"]:
        line += " | why: " + "; ".join(obs["reasons"])
    if obs["cpu_source"] != "/proc/stat":
        line += f" | cpu via {obs['cpu_source']}"
    if interval is not None:
        line += f" | watching every {interval:g}s"
    if log_path is not None:
        line += f" | log {log_path}"
    return line


def level_exit_code(level):
    if level == "critical":
        return EXIT_CRITICAL
    if level == "warning":
        return EXIT_WARNING
    return EXIT_OK


def should_log(obs, last_level, last_codes):
    level = obs["level"]
    codes = tuple(obs["reason_codes"])
    if last_level is None:
        return True
    if level != last_level:
        return True
    if level != "ok" and codes != last_codes:
        return True
    return False


def build_parser():
    parser = argparse.ArgumentParser(
        description="Watch Termux memory/swap/CPU pressure and warn before crashes."
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=DEFAULT_INTERVAL,
        help=f"poll interval in seconds (default: {DEFAULT_INTERVAL:g})",
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="poll once, print status, and exit without writing the log",
    )
    parser.add_argument(
        "--poll-count",
        type=int,
        default=0,
        help="stop after N polls (default: 0 = run until interrupted)",
    )
    parser.add_argument(
        "--warn-available-pct",
        type=float,
        default=DEFAULT_WARN_AVAILABLE_PCT,
        help=f"warn below this available RAM %% (default: {DEFAULT_WARN_AVAILABLE_PCT:g})",
    )
    parser.add_argument(
        "--crit-available-pct",
        type=float,
        default=DEFAULT_CRIT_AVAILABLE_PCT,
        help=f"critical below this available RAM %% (default: {DEFAULT_CRIT_AVAILABLE_PCT:g})",
    )
    parser.add_argument(
        "--warn-available-mb",
        type=float,
        default=DEFAULT_WARN_AVAILABLE_MB,
        help=f"warn below this available RAM MB (default: {DEFAULT_WARN_AVAILABLE_MB:g})",
    )
    parser.add_argument(
        "--crit-available-mb",
        type=float,
        default=DEFAULT_CRIT_AVAILABLE_MB,
        help=f"critical below this available RAM MB (default: {DEFAULT_CRIT_AVAILABLE_MB:g})",
    )
    parser.add_argument(
        "--warn-swap-free-pct",
        type=float,
        default=DEFAULT_WARN_SWAP_FREE_PCT,
        help=f"warn below this swap free %% (default: {DEFAULT_WARN_SWAP_FREE_PCT:g})",
    )
    parser.add_argument(
        "--warn-cpu-pct",
        type=float,
        default=DEFAULT_WARN_CPU_PCT,
        help=f"warn at/above this CPU %% (default: {DEFAULT_WARN_CPU_PCT:g})",
    )
    parser.add_argument(
        "--log",
        default=str(DEFAULT_LOG),
        help=f"JSONL log path (default: {DEFAULT_LOG})",
    )
    parser.add_argument(
        "--no-log",
        action="store_true",
        help="disable log writes",
    )
    parser.add_argument(
        "--exit-on-warning",
        action="store_true",
        help="exit nonzero (2 warning, 3 critical) when a threshold triggers",
    )
    parser.add_argument(
        "--exit-on-critical",
        action="store_true",
        help="keep monitoring through warnings; exit only on critical (3)",
    )
    parser.add_argument(
        "--notify-command",
        default=DEFAULT_NOTIFY_COMMAND,
        help=f"Termux notification command (default: {DEFAULT_NOTIFY_COMMAND})",
    )
    parser.add_argument(
        "--no-notify",
        action="store_true",
        help="disable Termux notification alerts",
    )
    return parser


def _validate_args(parser, args):
    if args.interval <= 0:
        parser.error("--interval must be positive")
    if args.poll_count < 0:
        parser.error("--poll-count cannot be negative")
    if args.once and args.poll_count > 1:
        parser.error("--once cannot be combined with --poll-count > 1")
    for name in (
        "warn_available_pct",
        "crit_available_pct",
        "warn_swap_free_pct",
        "warn_cpu_pct",
    ):
        value = getattr(args, name)
        if value <= 0 or value > 100:
            parser.error(f"--{name.replace('_', '-')} must be in (0, 100]")
    for name in ("warn_available_mb", "crit_available_mb"):
        if getattr(args, name) <= 0:
            parser.error(f"--{name.replace('_', '-')} must be positive")


def main(
    argv=None,
    *,
    read_mem=None,
    read_cpu=None,
    read_top=None,
    clock=time.time,
    sleep=time.sleep,
    stdout=None,
    stderr=None,
    notify=None,
):
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    read_mem = read_mem or read_meminfo
    read_cpu = read_cpu or read_cpu_times
    read_top = read_top or read_top_processes

    parser = build_parser()
    args = parser.parse_args(argv)
    _validate_args(parser, args)

    watcher = ResourceWatcher(
        warn_available_pct=args.warn_available_pct,
        crit_available_pct=args.crit_available_pct,
        warn_available_mb=args.warn_available_mb,
        crit_available_mb=args.crit_available_mb,
        warn_swap_free_pct=args.warn_swap_free_pct,
        warn_cpu_pct=args.warn_cpu_pct,
    )
    max_polls = 1 if args.once else (args.poll_count or None)
    polls = 0
    last_level = None
    last_codes = None
    logging_enabled = not args.no_log and not args.once
    notify_enabled = not args.no_notify and not args.once
    notify_fn = notify or (
        lambda level, record: send_termux_notification(
            level, record, command=args.notify_command
        )
    )
    logged_path = None

    try:
        # Prime CPU so even the first poll has a valid utilization delta.
        try:
            cpu0 = read_cpu()
            t0 = clock()
        except ResourceWatchError as exc:
            print(f"resource_watch: {exc}", file=stderr)
            return EXIT_ERROR
        watcher.prime_cpu(cpu0, t0)
        sleep(CPU_PROBE_DELAY)

        while True:
            try:
                cpu_times = read_cpu()
                mem = read_mem()
                top_procs = read_top()
            except ResourceWatchError as exc:
                print(f"resource_watch: {exc}", file=stderr)
                return EXIT_ERROR

            now = clock()
            obs = watcher.observe(mem, cpu_times, top_procs, now)

            changed = should_log(obs, last_level, last_codes)
            if changed:
                last_level = obs["level"]
                last_codes = tuple(obs["reason_codes"])
                if logging_enabled:
                    logged_path = append_record(args.log, obs)
                if notify_enabled and obs["level"] != "ok":
                    try:
                        notify_fn(obs["level"], obs)
                    except ResourceWatchError as exc:
                        print(
                            f"resource_watch: {exc}",
                            file=stderr,
                        )

            print(
                format_status(
                    obs,
                    interval=None if args.once else args.interval,
                    log_path=logged_path if logging_enabled else None,
                ),
                file=stdout,
            )

            if obs["level"] == "critical" and args.exit_on_critical:
                return EXIT_CRITICAL
            if obs["level"] != "ok" and args.exit_on_warning:
                return level_exit_code(obs["level"])

            polls += 1
            if max_polls is not None and polls >= max_polls:
                return EXIT_OK
            sleep(args.interval)
    except KeyboardInterrupt:
        print("resource_watch: interrupted", file=stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
