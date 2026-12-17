import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import resource_watch as rw


def meminfo_text(total_mb=4000, avail_mb=2000, swap_total_mb=2000, swap_free_mb=1800):
    def kb(mb):
        return int(round(mb * 1024))

    return (
        f"MemTotal:       {kb(total_mb)} kB\n"
        f"MemFree:        {kb(avail_mb)} kB\n"
        f"MemAvailable:   {kb(avail_mb)} kB\n"
        f"SwapTotal:      {kb(swap_total_mb)} kB\n"
        f"SwapFree:       {kb(swap_free_mb)} kB\n"
    )


def parses(avail_mb, total_mb):
    return rw.parse_meminfo(meminfo_text(total_mb, avail_mb))


def cpu_times(total, idle, source="/proc/stat", kind="stat"):
    return rw.CpuTimes(total=float(total), idle=float(idle), source=source, kind=kind)


def top_rows():
    return [{"pid": 9328, "comm": "python3", "rss_kb": 4911124, "rss_mb": 4796.0}]


class ParseTests(unittest.TestCase):
    def test_parse_meminfo_calculations(self):
        parsed = rw.parse_meminfo(
            meminfo_text(4000, 500, swap_total_mb=2000, swap_free_mb=200)
        )
        self.assertAlmostEqual(parsed["ram_total_mb"], 4000.0)
        self.assertAlmostEqual(parsed["ram_available_mb"], 500.0)
        self.assertAlmostEqual(parsed["ram_available_pct"], 12.5)
        self.assertAlmostEqual(parsed["swap_total_mb"], 2000.0)
        self.assertAlmostEqual(parsed["swap_used_mb"], 1800.0)
        self.assertAlmostEqual(parsed["swap_free_mb"], 200.0)
        self.assertAlmostEqual(parsed["swap_free_pct"], 10.0)

    def test_parse_meminfo_missing_malformed_and_zero_swap(self):
        with self.assertRaises(rw.ResourceWatchError) as ctx:
            rw.parse_meminfo("MemTotal: 1024 kB\n")
        self.assertIn("missing", str(ctx.exception))
        with self.assertRaises(rw.ResourceWatchError):
            rw.parse_meminfo("MemTotal: lots kB\n")
        with self.assertRaises(rw.ResourceWatchError):
            rw.parse_meminfo("not a meminfo line\n")
        no_swap = rw.parse_meminfo(
            "MemTotal: 1024000 kB\nMemAvailable: 512000 kB\n"
            "SwapTotal: 0 kB\nSwapFree: 0 kB\n"
        )
        self.assertIsNone(no_swap["swap_free_pct"])

    def test_parse_proc_stat(self):
        total, idle = rw.parse_proc_stat(
            "cpu  100 50 100 700 50 0 0 0 0 0\ncpu0 1 2 3 4\n"
        )
        self.assertEqual(total, 1000.0)
        self.assertEqual(idle, 750.0)
        with self.assertRaises(rw.ResourceWatchError):
            rw.parse_proc_stat("cpu0 1 2 3 4\n")
        with self.assertRaises(rw.ResourceWatchError):
            rw.parse_proc_stat("cpu x y z w\n")

    def test_parse_ps_output(self):
        rows = rw.parse_ps_output(
            " 10 2048 /usr/bin/python3\n 20 4096 bun\n 30 1024 sh\n", limit=2
        )
        self.assertEqual([r["pid"] for r in rows], [20, 10])
        self.assertEqual(rows[0]["rss_mb"], 4.0)
        with self.assertRaises(rw.ResourceWatchError):
            rw.parse_ps_output("not a row\n")
        with self.assertRaises(rw.ResourceWatchError):
            rw.parse_ps_output("\n")


class ReadErrorTests(unittest.TestCase):
    def test_read_meminfo_missing_file(self):
        with self.assertRaises(rw.ResourceWatchError) as ctx:
            rw.read_meminfo("/definitely/not/proc/meminfo")
        self.assertIn("could not read", str(ctx.exception))

    def test_read_cpu_times_missing_and_malformed(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(rw.ResourceWatchError):
                rw.read_cpu_times(Path(tmp) / "missing")
            bad = Path(tmp) / "stat"
            bad.write_text("cpu0 1 2 3 4\n", encoding="utf-8")
            with self.assertRaises(rw.ResourceWatchError):
                rw.read_cpu_times(bad)

    def test_read_top_processes_success_and_failures(self):
        good = subprocess.CompletedProcess(
            ["ps"], 0, stdout=" 10 2048 python3\n", stderr=""
        )
        with patch("resource_watch.subprocess.run", return_value=good):
            rows = rw.read_top_processes("ps")
            self.assertEqual(rows[0]["comm"], "python3")

        bad_json = subprocess.CompletedProcess(["ps"], 0, stdout="", stderr="")
        with patch("resource_watch.subprocess.run", return_value=bad_json):
            with self.assertRaises(rw.ResourceWatchError):
                rw.read_top_processes("ps")

        failed = subprocess.CompletedProcess(
            ["ps"], 7, stdout="", stderr="permission denied"
        )
        with patch("resource_watch.subprocess.run", return_value=failed):
            with self.assertRaises(rw.ResourceWatchError) as ctx:
                rw.read_top_processes("ps")
            self.assertIn("exit 7", str(ctx.exception))
            self.assertIn("permission denied", str(ctx.exception))

        with patch(
            "resource_watch.subprocess.run",
            side_effect=FileNotFoundError("nope"),
        ):
            with self.assertRaises(rw.ResourceWatchError) as ctx:
                rw.read_top_processes("ps")
            self.assertIn("not found", str(ctx.exception))


class WatcherTests(unittest.TestCase):
    def test_cpu_percent_delta_and_first_sample(self):
        watcher = rw.ResourceWatcher(hz=100, cpu_count=8)
        self.assertEqual(watcher._cpu_pct(cpu_times(1000, 750), 10.0)[0], None)
        watcher.prime_cpu(cpu_times(1000, 750), 10.0)
        obs = watcher.observe(
            parses(2000, 4000), cpu_times(1100, 790), top_rows(), 10.2
        )
        # dtotal=100, didle=40 -> 60% busy
        self.assertAlmostEqual(obs["cpu_pct"], 60.0)

    def test_pids_fallback_cpu_normalized_by_cpus(self):
        watcher = rw.ResourceWatcher(hz=100, cpu_count=8)
        watcher.prime_cpu(cpu_times(1000, 0, "proc-pids", "pids"), 0.0)
        obs = watcher.observe(
            parses(2000, 4000),
            cpu_times(1016, 0, "proc-pids", "pids"),
            top_rows(),
            0.2,
        )
        # 16 busy jiffies / (0.2s * 100hz * 8cpus) = 10%
        self.assertAlmostEqual(obs["cpu_pct"], 10.0)

    def test_source_change_gives_no_cpu(self):
        watcher = rw.ResourceWatcher()
        watcher.prime_cpu(cpu_times(100, 50), 0.0)
        obs = watcher.observe(
            parses(2000, 4000),
            cpu_times(200, 0, "proc-pids", "pids"),
            top_rows(),
            1.0,
        )
        self.assertIsNone(obs["cpu_pct"])

    def test_threshold_levels_and_reasons(self):
        watcher = rw.ResourceWatcher()
        watcher.prime_cpu(cpu_times(1000, 500), 0.0)

        ok = watcher.observe(parses(2000, 4000), cpu_times(2000, 900), top_rows(), 1.0)
        self.assertEqual(ok["level"], "ok")
        self.assertEqual(ok["reasons"], [])

        # 320MB / 4000MB = 8% -> below warn 10% and warn 600MB.
        watcher.prime_cpu(cpu_times(1000, 500), 2.0)
        warn = watcher.observe(
            parses(320, 4000),
            cpu_times(2000, 900),
            top_rows(),
            3.0,
        )
        self.assertEqual(warn["level"], "warning")
        self.assertIn("ram_pct_warn", warn["reason_codes"])
        self.assertIn("ram_mb_warn", warn["reason_codes"])
        self.assertTrue(any("RAM available" in r for r in warn["reasons"]))

        # 150MB / 4000MB = 3.75% -> below crit pct 5% and crit 300MB.
        watcher.prime_cpu(cpu_times(1000, 500), 4.0)
        crit = watcher.observe(
            parses(150, 4000),
            cpu_times(2000, 900),
            top_rows(),
            5.0,
        )
        self.assertEqual(crit["level"], "critical")
        self.assertIn("ram_pct_crit", crit["reason_codes"])
        self.assertIn("ram_mb_crit", crit["reason_codes"])

    def test_mb_only_swap_and_cpu_warnings(self):
        watcher = rw.ResourceWatcher(
            warn_available_pct=1, crit_available_pct=0.5, warn_available_mb=600, crit_available_mb=300
        )
        watcher.prime_cpu(cpu_times(1000, 500), 0.0)
        mb_warn = watcher.observe(
            parses(500, 10000), cpu_times(2000, 900), [], 1.0
        )
        self.assertEqual(mb_warn["level"], "warning")
        self.assertEqual(mb_warn["reason_codes"], ["ram_mb_warn"])

        watcher.prime_cpu(cpu_times(1000, 500), 2.0)
        swap_warn = watcher.observe(
            rw.parse_meminfo(meminfo_text(4000, 2000, 1000, 50)),
            cpu_times(2000, 900),
            [],
            3.0,
        )
        self.assertEqual(swap_warn["level"], "warning")
        self.assertIn("swap_free_warn", swap_warn["reason_codes"])
        self.assertTrue(any("swap free" in r for r in swap_warn["reasons"]))

        watcher.prime_cpu(cpu_times(1000, 500), 4.0)
        cpu_warn = watcher.observe(
            parses(2000, 4000), cpu_times(3000, 500), [], 5.0
        )
        self.assertEqual(cpu_warn["level"], "warning")
        self.assertIn("cpu_warn", cpu_warn["reason_codes"])
        self.assertAlmostEqual(cpu_warn["cpu_pct"], 100.0)

        # No swap configured skips swap threshold.
        watcher.prime_cpu(cpu_times(1000, 500), 6.0)
        no_swap = watcher.observe(
            rw.parse_meminfo(
                "MemTotal: 4096000 kB\nMemAvailable: 2048000 kB\n"
                "SwapTotal: 0 kB\nSwapFree: 0 kB\n"
            ),
            cpu_times(2000, 900),
            [],
            7.0,
        )
        self.assertEqual(no_swap["level"], "ok")


class LogAndMainTests(unittest.TestCase):
    def test_log_append_and_dedup_helper(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "sub" / "resource.log"
            watcher = rw.ResourceWatcher()
            watcher.prime_cpu(cpu_times(1000, 500), 0.0)
            obs = watcher.observe(parses(2000, 4000), cpu_times(2000, 900), top_rows(), 1.0)
            rw.append_record(log_path, obs)
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            row = json.loads(lines[0])
            self.assertEqual(row["level"], "ok")
            self.assertAlmostEqual(row["ram_available_mb"], 2000.0)
            self.assertAlmostEqual(row["cpu_pct"], 60.0)

        ok = {"level": "ok", "reason_codes": []}
        warn = {"level": "warning", "reason_codes": ["ram_mb_warn"]}
        warn_cpu = {"level": "warning", "reason_codes": ["cpu_warn"]}
        crit = {"level": "critical", "reason_codes": ["ram_mb_crit"]}
        self.assertTrue(rw.should_log(ok, None, None))
        self.assertFalse(rw.should_log(ok, "ok", ()))
        self.assertTrue(rw.should_log(warn, "ok", ()))
        self.assertFalse(rw.should_log(warn, "warning", ("ram_mb_warn",)))
        self.assertTrue(rw.should_log(warn_cpu, "warning", ("ram_mb_warn",)))
        self.assertTrue(rw.should_log(crit, "warning", ("cpu_warn",)))
        self.assertTrue(rw.should_log(ok, "critical", ("ram_mb_crit",)))
        self.assertFalse(rw.should_log(ok, "ok", ()))

    def test_main_once_prints_without_logging(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "should_not_exist.log"
            out = io.StringIO()
            err = io.StringIO()
            sleeps = []
            mem = parses(2000, 4000)
            cpus = iter([cpu_times(1000, 500), cpu_times(1100, 550)])
            clocks = iter([100.0, 100.2])
            rc = rw.main(
                ["--once", "--log", str(log_path)],
                read_mem=lambda: mem,
                read_cpu=lambda: next(cpus),
                read_top=top_rows,
                clock=lambda: next(clocks),
                sleep=sleeps.append,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(sleeps, [rw.CPU_PROBE_DELAY])
            self.assertIn("[OK] RAM avail 2000MB/4000MB (50.0%)", out.getvalue())
            self.assertIn("CPU 50.0%", out.getvalue())
            self.assertIn("top: python3 4796MB", out.getvalue())
            self.assertFalse(log_path.exists())

    def test_main_exit_on_warning_codes_and_reasons(self):
        warning_mem = parses(200, 4000)

        def run_once(mem, exit_on_warning=True):
            out = io.StringIO()
            err = io.StringIO()
            cpus = iter([cpu_times(1000, 500), cpu_times(1100, 550)])
            clocks = iter([1.0, 1.2])
            argv = ["--once", "--no-log"]
            if exit_on_warning:
                argv.append("--exit-on-warning")
            rc = rw.main(
                argv,
                read_mem=lambda: mem,
                read_cpu=lambda: next(cpus),
                read_top=top_rows,
                clock=lambda: next(clocks),
                sleep=lambda s: None,
                stdout=out,
                stderr=err,
            )
            return rc, out.getvalue(), err.getvalue()

        rc, out, err = run_once(warning_mem)
        self.assertEqual(rc, rw.EXIT_CRITICAL)
        self.assertEqual(err, "")
        self.assertIn("[CRIT]", out)
        self.assertIn("why:", out)
        self.assertIn("RAM available", out)

        rc, out, _ = run_once(parses(500, 4000))
        self.assertEqual(rc, rw.EXIT_WARNING)
        self.assertIn("[WARN]", out)

        rc, out, _ = run_once(parses(500, 4000), exit_on_warning=False)
        self.assertEqual(rc, rw.EXIT_OK)

        rc, out, _ = run_once(parses(2000, 4000), exit_on_warning=False)
        self.assertEqual(rc, rw.EXIT_OK)

    def test_main_poll_count_logs_suppresses_duplicates_and_sleeps(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "resource.log"
            out = io.StringIO()
            err = io.StringIO()
            sleeps = []
            mems = iter(
                [
                    parses(500, 4000),  # warn
                    parses(490, 4000),  # still warn (RAM drift, same level)
                    parses(2000, 4000),  # ok
                ]
            )
            # prime + 3 polls
            cpus = iter(
                [
                    cpu_times(1000, 500),
                    cpu_times(1100, 550),
                    cpu_times(1200, 600),
                    cpu_times(1300, 650),
                ]
            )
            clocks = iter([100.0, 100.2, 120.0, 140.0])
            rc = rw.main(
                ["--interval", "20", "--poll-count", "3", "--log", str(log_path)],
                read_mem=lambda: next(mems),
                read_cpu=lambda: next(cpus),
                read_top=top_rows,
                clock=lambda: next(clocks),
                sleep=sleeps.append,
                stdout=out,
                stderr=err,
                notify=lambda level, record: None,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(sleeps, [rw.CPU_PROBE_DELAY, 20.0, 20.0])
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 2)  # warning + transition to ok
            self.assertEqual(json.loads(lines[0])["level"], "warning")
            self.assertEqual(json.loads(lines[1])["level"], "ok")
            self.assertEqual(out.getvalue().count("[WARN]"), 2)
            self.assertEqual(out.getvalue().count("[OK]"), 1)

    def test_main_logging_disabled_with_no_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "resource.log"
            mems = iter([parses(2000, 4000)])
            cpus = iter([cpu_times(1000, 500), cpu_times(1100, 550)])
            clocks = iter([1.0, 1.2])
            rc = rw.main(
                ["--poll-count", "1", "--no-log", "--log", str(log_path)],
                read_mem=lambda: next(mems),
                read_cpu=lambda: next(cpus),
                read_top=top_rows,
                clock=lambda: next(clocks),
                sleep=lambda s: None,
                stdout=io.StringIO(),
                stderr=io.StringIO(),
            )
            self.assertEqual(rc, 0)
            self.assertFalse(log_path.exists())

    def test_main_errors_exit_nonzero_without_looping(self):
        def fail_mem():
            raise rw.ResourceWatchError("bad meminfo")

        def fail_cpu():
            raise rw.ResourceWatchError("bad stat")

        def fail_ps():
            raise rw.ResourceWatchError("ps failed")

        for label, failing in (("mem", "mem"), ("cpu", "cpu"), ("ps", "ps")):
            calls = []
            out = io.StringIO()
            err = io.StringIO()
            sleeps = []

            def cpu():
                calls.append(1)
                return cpu_times(1000 + len(calls), 500)

            mem_fn = fail_mem if failing == "mem" else (lambda: parses(2000, 4000))
            cpu_fn = fail_cpu if failing == "cpu" else cpu
            top_fn = fail_ps if failing == "ps" else top_rows
            rc = rw.main(
                ["--poll-count", "5"],
                read_mem=mem_fn,
                read_cpu=cpu_fn,
                read_top=top_fn,
                clock=lambda: 10.0,
                sleep=sleeps.append,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, rw.EXIT_ERROR, label)
            self.assertIn("resource_watch:", err.getvalue(), label)
            expected_sleeps = [] if failing == "cpu" else [rw.CPU_PROBE_DELAY]
            self.assertEqual(sleeps, expected_sleeps, label)
            self.assertLessEqual(len(calls), 2, label)

    def test_main_rejects_bad_args(self):
        err = io.StringIO()
        for argv in (
            ["--once", "--poll-count", "2"],
            ["--interval", "0"],
            ["--warn-cpu-pct", "150"],
        ):
            with patch("sys.stderr", err):
                with self.assertRaises(SystemExit):
                    rw.main(argv)

    def test_send_termux_notification_builds_command(self):
        class Proc:
            returncode = 0
            stdout = ""
            stderr = ""

        seen = {}

        def fake_run(cmd, **kwargs):
            seen["cmd"] = cmd
            seen["timeout"] = kwargs.get("timeout")
            return Proc()

        record = {
            "ram_available_mb": 400.0,
            "ram_available_pct": 10.0,
            "swap_free_pct": 50.0,
            "top_processes": ["python3 3000MB"],
            "reasons": ["RAM available 10.0% < warn 15%"],
        }
        with patch("resource_watch.subprocess.run", fake_run):
            self.assertTrue(
                rw.send_termux_notification(
                    "warning", record, command="termux-notification"
                )
            )
        self.assertEqual(seen["cmd"][0], "termux-notification")
        self.assertIn("--title", seen["cmd"])
        self.assertIn("Termux resource warning", seen["cmd"])
        self.assertIn("--priority", seen["cmd"])
        self.assertIn("high", seen["cmd"])
        self.assertIn("--id", seen["cmd"])
        self.assertIn("RAM available 10.0% < warn 15%", seen["cmd"][4])

    def test_send_termux_notification_errors(self):
        record = {
            "reasons": [],
            "ram_available_mb": 100.0,
            "ram_available_pct": 1.0,
            "swap_free_pct": None,
            "top_processes": [],
        }
        with patch("resource_watch.subprocess.run", side_effect=FileNotFoundError):
            with self.assertRaises(rw.ResourceWatchError):
                rw.send_termux_notification("warning", record)
        class BadProc:
            returncode = 1
            stdout = ""
            stderr = "no notification service"
        with patch("resource_watch.subprocess.run", return_value=BadProc()):
            with self.assertRaises(rw.ResourceWatchError):
                rw.send_termux_notification("critical", record)

    def test_exit_on_critical_keeps_monitoring_through_warning(self):
        mems = iter([parses(350, 4000), parses(100, 4000)])
        cpus = iter([
            cpu_times(1000, 500),
            cpu_times(1100, 550),
            cpu_times(1200, 600),
        ])
        out = io.StringIO()
        rc = rw.main(
            ["--poll-count", "2", "--no-log", "--no-notify", "--exit-on-critical"],
            read_mem=lambda: next(mems),
            read_cpu=lambda: next(cpus),
            read_top=top_rows,
            clock=lambda: 10.0,
            sleep=lambda s: None,
            stdout=out,
            stderr=io.StringIO(),
        )
        self.assertEqual(rc, rw.EXIT_CRITICAL)
        self.assertIn("[WARN]", out.getvalue())
        self.assertIn("[CRIT]", out.getvalue())

    def test_main_notifies_on_new_warning_only_and_no_notify_flag(self):
        mems = iter([parses(500, 4000), parses(490, 4000), parses(2000, 4000)])
        cpus = iter([
            cpu_times(1000, 500),
            cpu_times(1100, 550),
            cpu_times(1200, 600),
            cpu_times(1300, 650),
        ])
        sleeps = []
        sent = []
        rc = rw.main(
            ["--poll-count", "3", "--no-log"],
            read_mem=lambda: next(mems),
            read_cpu=lambda: next(cpus),
            read_top=top_rows,
            clock=lambda: 10.0,
            sleep=sleeps.append,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            notify=lambda level, record: sent.append(level),
        )
        self.assertEqual(rc, 0)
        self.assertEqual(sent, ["warning"])

        mems2 = iter([parses(500, 4000)])
        cpus2 = iter([cpu_times(1000, 500), cpu_times(1100, 550)])
        sent2 = []
        rw.main(
            ["--poll-count", "1", "--no-log", "--no-notify"],
            read_mem=lambda: next(mems2),
            read_cpu=lambda: next(cpus2),
            read_top=top_rows,
            clock=lambda: 10.0,
            sleep=lambda s: None,
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            notify=lambda level, record: sent2.append(level),
        )
        self.assertEqual(sent2, [])


if __name__ == "__main__":
    unittest.main()
