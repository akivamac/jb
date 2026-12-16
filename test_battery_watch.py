import io
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import battery_watch as bw


def status(level, state="DISCHARGING", plugged="UNPLUGGED", temp=31.2):
    return {
        "percentage": level,
        "status": state,
        "plugged": plugged,
        "temperature": temp,
    }


class BatteryStatusTests(unittest.TestCase):
    def test_parse_status_normalizes_fields(self):
        parsed = bw.parse_battery_status(
            {
                "percentage": 42,
                "status": "DISCHARGING",
                "plugged": "UNPLUGGED",
                "temperature": "30.5",
            }
        )
        self.assertEqual(parsed["level"], 42)
        self.assertEqual(parsed["temperature"], 30.5)
        self.assertFalse(parsed["charging"])

    def test_parse_status_detects_charging(self):
        parsed = bw.parse_battery_status(
            {"percentage": 50, "status": "CHARGING", "plugged": "PLUGGED_USB"}
        )
        self.assertTrue(parsed["charging"])

    def test_parse_status_rejects_missing_or_bad_percentage(self):
        with self.assertRaises(bw.BatteryWatchError):
            bw.parse_battery_status({"status": "DISCHARGING"})
        with self.assertRaises(bw.BatteryWatchError):
            bw.parse_battery_status({"percentage": "low"})
        with self.assertRaises(bw.BatteryWatchError):
            bw.parse_battery_status({"percentage": 101})

    def test_read_status_missing_command_is_clear_error(self):
        with self.assertRaises(bw.BatteryWatchError) as ctx:
            bw.read_battery_status(
                command="definitely-not-a-real-battery-command-xyz"
            )
        self.assertIn("not found", str(ctx.exception))

    def test_read_status_invalid_json_and_nonzero_exit(self):
        bad_json = subprocess.CompletedProcess(
            ["cmd"], 0, stdout="not json", stderr=""
        )
        with patch("battery_watch.subprocess.run", return_value=bad_json):
            with self.assertRaises(bw.BatteryWatchError) as ctx:
                bw.read_battery_status("cmd")
            self.assertIn("invalid JSON", str(ctx.exception))

        failed = subprocess.CompletedProcess(
            ["cmd"], 7, stdout="", stderr="permission denied"
        )
        with patch("battery_watch.subprocess.run", return_value=failed):
            with self.assertRaises(bw.BatteryWatchError) as ctx:
                bw.read_battery_status("cmd")
            self.assertIn("exit 7", str(ctx.exception))
            self.assertIn("permission denied", str(ctx.exception))

    def test_read_status_success(self):
        raw = status(33)
        good = subprocess.CompletedProcess(
            ["cmd"], 0, stdout=json.dumps(raw), stderr=""
        )
        with patch("battery_watch.subprocess.run", return_value=good):
            self.assertEqual(bw.read_battery_status("cmd"), raw)


class WatcherTests(unittest.TestCase):
    def test_start_and_no_duplicate_on_unchanged_poll(self):
        watcher = bw.BatteryWatcher(window_minutes=60)
        start = watcher.observe(bw.parse_battery_status(status(80)), 0.0)
        self.assertEqual(start["event"], "start")
        self.assertEqual(start["level"], 80)
        self.assertIsNone(watcher.observe(bw.parse_battery_status(status(80)), 60.0))
        self.assertIsNone(watcher.observe(bw.parse_battery_status(status(80)), 120.0))

    def test_drop_speed_math_and_unchanged_polls_ignored(self):
        watcher = bw.BatteryWatcher(window_minutes=60)
        watcher.observe(bw.parse_battery_status(status(80)), 0.0)
        watcher.observe(bw.parse_battery_status(status(80)), 600.0)
        record = watcher.observe(bw.parse_battery_status(status(79)), 900.0)
        self.assertIsNotNone(record)
        self.assertEqual(record["event"], "level_change")
        self.assertEqual(record["direction"], "drop")
        self.assertEqual(record["prev_level"], 80)
        self.assertEqual(record["level"], 79)
        self.assertEqual(record["delta_pct"], -1)
        self.assertAlmostEqual(record["elapsed_s"], 900.0)
        # -1% over 900s = -4%/h
        self.assertAlmostEqual(record["rate_pct_per_hour"], -4.0)
        self.assertAlmostEqual(record["window_rate_pct_per_hour"], -4.0)
        self.assertAlmostEqual(record["overall_rate_pct_per_hour"], -4.0)

    def test_rise_direction_and_rolling_window_pruning(self):
        watcher = bw.BatteryWatcher(window_minutes=60)
        watcher.observe(bw.parse_battery_status(status(80)), 0.0)
        r1 = watcher.observe(bw.parse_battery_status(status(79)), 600.0)
        self.assertAlmostEqual(r1["rate_pct_per_hour"], -6.0)
        watcher.observe(bw.parse_battery_status(status(78)), 1800.0)
        r3 = watcher.observe(bw.parse_battery_status(status(77)), 7200.0)
        # Previous level was 78 at t=1800; elapsed=5400s -> -0.6667%/h
        self.assertAlmostEqual(r3["rate_pct_per_hour"], -1 * 3600.0 / 5400.0)
        # Window anchor is 78 at t=1800 -> 77 at t=7200: -1% / 1.5h
        self.assertAlmostEqual(r3["window_rate_pct_per_hour"], -1.0 / 1.5)
        # Overall from 80 at t=0 -> 77 at t=7200: -3% / 2h
        self.assertAlmostEqual(r3["overall_rate_pct_per_hour"], -1.5)

        rise_watcher = bw.BatteryWatcher()
        rise_watcher.observe(bw.parse_battery_status(status(50)), 0.0)
        rise = rise_watcher.observe(bw.parse_battery_status(status(51)), 1800.0)
        self.assertEqual(rise["direction"], "rise")
        self.assertEqual(rise["delta_pct"], 1)
        self.assertAlmostEqual(rise["rate_pct_per_hour"], 2.0)

    def test_charging_transition_resets_drain_rates(self):
        watcher = bw.BatteryWatcher(window_minutes=60)
        watcher.observe(bw.parse_battery_status(status(50)), 0.0)
        watcher.observe(bw.parse_battery_status(status(49)), 3600.0)

        charging = status(49, "CHARGING", "PLUGGED_AC")
        transition = watcher.observe(bw.parse_battery_status(charging), 4000.0)
        self.assertEqual(transition["event"], "charging_state_change")
        self.assertEqual(transition["direction"], "to_charging")
        self.assertIsNone(transition["rate_pct_per_hour"])

        rise = watcher.observe(
            bw.parse_battery_status(status(50, "CHARGING", "PLUGGED_AC")), 4600.0
        )
        self.assertEqual(rise["direction"], "rise")
        self.assertAlmostEqual(rise["rate_pct_per_hour"], 6.0)
        self.assertIsNone(rise["window_rate_pct_per_hour"])
        self.assertIsNone(rise["overall_rate_pct_per_hour"])

        unplug = watcher.observe(
            bw.parse_battery_status(status(51, "DISCHARGING", "UNPLUGGED")), 5400.0
        )
        self.assertEqual(unplug["event"], "charging_state_change")
        self.assertEqual(unplug["direction"], "to_discharging")

        drop = watcher.observe(
            bw.parse_battery_status(status(50, "DISCHARGING", "UNPLUGGED")), 9000.0
        )
        self.assertEqual(drop["direction"], "drop")
        self.assertAlmostEqual(drop["rate_pct_per_hour"], -1.0)
        self.assertAlmostEqual(drop["window_rate_pct_per_hour"], -1.0)
        self.assertAlmostEqual(drop["overall_rate_pct_per_hour"], -1.0)


class LogAndMainTests(unittest.TestCase):
    def test_log_header_and_rows_only_on_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "sub" / "battery.log"
            watcher = bw.BatteryWatcher()
            records = []
            for level, t in [(80, 0.0), (80, 60.0), (79, 120.0), (79, 180.0)]:
                rec = watcher.observe(bw.parse_battery_status(status(level)), t)
                if rec:
                    records.append(rec)
                    bw.append_record(log_path, rec)

            self.assertEqual(len(records), 2)
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)  # header + start + one change
            self.assertEqual(lines[0].split("\t"), bw.LOG_FIELDS)
            row = dict(zip(lines[0].split("\t"), lines[2].split("\t")))
            self.assertEqual(row["event"], "level_change")
            self.assertEqual(row["prev_level"], "80")
            self.assertEqual(row["level"], "79")
            self.assertEqual(row["direction"], "drop")
            self.assertAlmostEqual(float(row["rate_pct_per_hour"]), -30.0)

            # A second appended file continues without another header.
            bw.append_record(log_path, records[0])
            lines = log_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 4)
            self.assertEqual(lines[0], "\t".join(bw.LOG_FIELDS))

    def test_main_poll_count_logs_and_sleeps(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "battery.log"
            samples = iter([status(80), status(80), status(79)])
            clock_values = iter([100.0, 160.0, 220.0])
            sleeps = []
            out = io.StringIO()
            err = io.StringIO()
            rc = bw.main(
                [
                    "--interval",
                    "60",
                    "--poll-count",
                    "3",
                    "--log",
                    str(log_path),
                ],
                read_status=lambda cmd: next(samples),
                clock=lambda: next(clock_values),
                sleep=sleeps.append,
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertEqual(sleeps, [60.0, 60.0])
            self.assertIn("Battery 80% -> 79%", out.getvalue())
            self.assertEqual(len(log_path.read_text().splitlines()), 3)

    def test_main_once_prints_without_logging(self):
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "should_not_exist.log"
            out = io.StringIO()
            err = io.StringIO()
            rc = bw.main(
                ["--once", "--log", str(log_path)],
                read_status=lambda cmd: status(3),
                clock=lambda: 10.0,
                sleep=lambda s: self.fail("sleep should not be called"),
                stdout=out,
                stderr=err,
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err.getvalue(), "")
            self.assertIn("Battery 3%", out.getvalue())
            self.assertFalse(log_path.exists())

    def test_main_error_exits_nonzero_without_looping(self):
        calls = []
        out = io.StringIO()
        err = io.StringIO()

        def failing_read(cmd):
            calls.append(cmd)
            raise bw.BatteryWatchError("missing termux-api")

        rc = bw.main(
            ["--poll-count", "5"],
            read_status=failing_read,
            clock=lambda: 1.0,
            sleep=lambda s: self.fail("should not sleep after error"),
            stdout=out,
            stderr=err,
        )
        self.assertEqual(rc, 1)
        self.assertEqual(len(calls), 1)
        self.assertIn("missing termux-api", err.getvalue())


if __name__ == "__main__":
    unittest.main()
