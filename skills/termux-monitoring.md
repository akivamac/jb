# Termux Monitoring

## When to use
Watching tablet battery drain or RAM/swap/CPU pressure in Termux, and starting the repo servers.

## Steps

### Battery (`battery_watch.py`)
```bash
python3 battery_watch.py --once
python3 battery_watch.py --interval 120 --poll-count 3 --log ~/.battery_drain.log
```
- Requires `termux-api` and the Termux:API app (`termux-battery-status`, 10s timeout); missing/bad command exits `1` with stderr and does not loop; Ctrl+C exits `130`; bad options exit `2`.
- Defaults: `--interval 120` seconds, `--window-minutes 60`, TSV log `~/.battery_drain.log`; `--once` prints one snapshot without logging; `--poll-count N` stops after N polls.
- Reports only a start record, 1%+ level changes (drop/rise rate `%/h`), and charging-state changes; charging/discharging transitions reset rates; unchanged polls are not logged. See `docs/battery-watch.md`. It does not send notifications.

### Resource (`resource_watch.py`)
```bash
python3 resource_watch.py --once
python3 resource_watch.py --interval 20 --exit-on-warning
python3 resource_watch.py --poll-count 3 --no-log --no-notify
```
- Polls `/proc/meminfo`, `/proc/stat` (falls back to per-task stats when denied; CPU source shown as `proc-pids`), and top 3 RSS processes. Defaults: interval `20s`, JSONL log `~/.resource_watch.log`, top limit `3`.
- Default thresholds:
  - RAM warning: available `<10%` or `<600MB`; critical: `<5%` or `<300MB` (critical overrides RAM warning).
  - Swap warning: free `<10%` (skipped when no swap).
  - CPU warning: `>=95%`.
- Logs on first poll and on level/reason-code changes (not unchanged polls). Sends a `termux-notification` alert on new or changed warning/critical states (title `Termux resource warning` / `CRITICAL`, priority `high` / `max`, id `resource-watch`) with reasons, RAM, swap, and top processes—this alerts before a Termux crash. Notification failure is printed to stderr and watching continues; `--no-notify` disables alerts; `--once` disables log and notify.
- `--exit-on-warning` returns `2` on warning, `3` on critical, `1` on read/config error, `130` on Ctrl+C, `0` on normal completion/`--once`/poll-count; without it the watcher keeps polling. `--exit-on-critical` keeps monitoring through warnings and exits only on critical (useful during heavy training spikes). Observed in a recent session: a 15% warning threshold fired repeatedly during a brief per-step training RAM spike (~4.5GB) that recovered; thresholds were lowered to 10% warning / 5% critical so warnings don't spam before actual crash risk.
- Tests: `python3 -m unittest test_battery_watch.py test_resource_watch.py`.

### Servers
- `joe-st` is defined in `~/.joe_aliases.sh`; if available, run `source ~/.joe_aliases.sh && joe-st` (it starts chat on port 9090 and training dashboard on port 9091 only if not already listening; logs `~/.joe-server.log` and `~/.joe-training.log`). Otherwise start `python3 server.py` / `python3 training_server.py` directly.

## Do not do this
- Do not ignore resource warnings during heavy generation; stop or reduce heavy jobs before RAM pressure crashes Termux.
- Do not start duplicate servers when the ports are already running.
- Do not inspect `.env.local` or `data/api_key` while troubleshooting.
