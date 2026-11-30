# Training Dashboard CLI

The CLI is a responsive curses dashboard with expert cards, live status, a selected-card loss sparkline, and clickable footer controls. It adapts its card grid and toolbar to the current terminal dimensions, including a compact card layout on short screens.

## Launch

```bash
python3 training_server.py
python3 training_cli.py
```

Use `--url URL` or `TRAINING_URL` for another API server. Use `--once` for plain status output. The layout recalculates from the actual terminal width and height after resize.

## Controls

- `1` or Enter: start, stop, or dequeue the selected expert. Starting offers Fast, Balanced, and Thorough presets, custom step counts, and optional advanced training settings.
- `2` or P: pause/resume selected training.
- `3` or L: show run log/status data.
- `4` or C: test chat.
- `5` or S: test suite.
- `6` or A: queue-all.
- `7` or M: move the selected queued expert or set maximum concurrency.
- Arrow keys: select and page.
- R: refresh; Q/Esc: quit; mouse: select cards or click buttons.

On narrow terminals the layout falls back to fewer columns and wraps the action buttons when space allows. Under 12 rows, it shows a resize prompt rather than drawing overlapping panels. The full HTML dashboard remains available at `http://localhost:9091`.
