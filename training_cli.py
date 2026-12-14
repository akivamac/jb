#!/usr/bin/env python3
"""JoeBrain terminal dashboard with overflow-safe responsive curses layout."""

import argparse
import curses
import json
import math
import os
import sys
import time
import re
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

DEFAULT_URL = os.environ.get("TRAINING_URL", "http://localhost:9091")
PRESETS = {
    "fast": {"steps": 500, "batch": 4, "log": 10, "sample": 200},
    "balanced": {"steps": 2000, "batch": 8, "log": 25, "sample": 500},
    "thorough": {"steps": 4000, "batch": 4, "log": 25, "sample": 500},
}


class ApiError(Exception):
    pass


def render_markdown_terminal(markdown):
    """Render supported Markdown with terminal styles and no raw markers."""
    lines = str(markdown if markdown is not None else "").splitlines()
    out = []
    i = 0

    def clean(text):
        return "".join(
            char for char in text if ord(char) >= 32 and not 127 <= ord(char) < 160
        ).replace("\t", "    ")

    def inline(text):
        text = clean(text)
        code = []

        def save_code(match):
            code.append("\033[36m" + match.group(1) + "\033[0m")
            return f"\x00CODE{len(code) - 1}\x00"

        text = re.sub(r'`([^`]+)`', save_code, text)
        text = re.sub(
            r'\*\*([^*]+)\*\*|__([^_]+)__',
            lambda match: "\033[1m" + (match.group(1) or match.group(2)) + "\033[0m",
            text,
        )
        text = re.sub(
            r'\*([^*]+)\*|_([^_]+)_',
            lambda match: "\033[3m" + (match.group(1) or match.group(2)) + "\033[0m",
            text,
        )
        for index, value in enumerate(code):
            text = text.replace(f"\x00CODE{index}\x00", value)
        return text

    while i < len(lines):
        match = re.match(r'^(`{3,}|~{3,})(.*)$', lines[i].strip())
        if match:
            language = match.group(2).strip()
            i += 1
            code = []
            while i < len(lines) and not re.match(r'^(`{3,}|~{3,})\s*$', lines[i].strip()):
                code.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            label = ("[" + language + "]") if language else "[code]"
            label = "\033[1;36m" + label + "\033[0m"
            out.append(label)
            out.extend("    \033[2;37m" + clean(line) + "\033[0m" for line in code)
            continue

        line = clean(lines[i])
        heading = re.match(r'^#{1,6}\s+(.+)$', line)
        if heading:
            line = "\033[1;36m" + inline(heading.group(1)) + "\033[0m"
            out.append(line)
            i += 1
            continue

        bullet = re.match(r'^(\s*)[-*+]\s+(.+)$', line)
        if bullet:
            line = "  • " + bullet.group(2)
        else:
            ordered = re.match(r'^(\s*)\d+\.\s+(.+)$', line)
            if ordered:
                line = "  " + ordered.group(2)

        out.append(inline(line))
        i += 1
    return "\n".join(out)


def wrap_styled_terminal_line(line, width):
    """Split ANSI-styled text into width-limited segments with curses attributes."""
    rows = [[]]
    column = 0
    bold = italic = dim = False
    color = False
    ansi = re.compile(r'\033\[([0-9;]*)m')

    def current_attr():
        attr = curses.A_NORMAL
        if bold:
            attr |= curses.A_BOLD
        if italic:
            attr |= curses.A_UNDERLINE
        if dim:
            attr |= curses.A_DIM
        if color:
            try:
                attr |= curses.color_pair(6)
            except curses.error:
                pass
        return attr

    def append(text, attr):
        if rows[-1] and rows[-1][-1][1] == attr:
            previous, _previous_attr = rows[-1][-1]
            rows[-1][-1] = (previous + text, attr)
        else:
            rows[-1].append((text, attr))

    position = 0
    for match in ansi.finditer(line):
        text = line[position:match.start()]
        for char in text:
            if ord(char) < 32 and char != "\t":
                continue
            if column >= width:
                rows.append([])
                column = 0
            append(char, current_attr())
            column += 1
        codes = [int(code) for code in match.group(1).split(";") if code]
        if not codes or 0 in codes:
            bold = italic = dim = color = False
        for code in codes:
            if code == 1:
                bold = True
            elif code == 2:
                dim = True
            elif code == 3:
                italic = True
            elif code == 36 or code == 37:
                color = True
        position = match.end()

    for char in line[position:]:
        if ord(char) < 32 and char != "\t":
            continue
        if column >= width:
            rows.append([])
            column = 0
        append(char, current_attr())
        column += 1
    return rows


class Api:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")

    def request(self, path, payload=None, on_event=None):
        body = json.dumps(payload).encode() if payload is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        try:
            with urlopen(Request(self.base_url + path, data=body, headers=headers),
                         timeout=None if on_event else 30) as response:
                if on_event:
                    for raw in response:
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line.startswith("data:"):
                            continue
                        try:
                            event = json.loads(line[5:].strip())
                        except ValueError:
                            continue
                        on_event(event)
                        if event.get("done"):
                            if event.get("error"):
                                raise ApiError(event["error"])
                            return event
                    return {}
                raw = response.read()
        except HTTPError as exc:
            try:
                detail = json.loads(exc.read()).get("error", str(exc))
            except (ValueError, AttributeError):
                detail = str(exc)
            raise ApiError(str(detail)) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ApiError(f"Cannot reach {self.base_url}: {exc}") from exc
        try:
            result = json.loads(raw) if raw else {}
        except ValueError as exc:
            raise ApiError("Server returned invalid JSON") from exc
        if isinstance(result, dict) and result.get("error"):
            raise ApiError(result["error"])
        return result

    def get(self, path):
        return self.request(path)

    def post(self, path, payload=None, on_event=None):
        return self.request(path, payload or {}, on_event=on_event)


class TrainingUI:
    REFRESH_SECONDS = 3
    CARD_HEIGHT = 8
    GAP = 1

    def __init__(self, screen, api):
        self.screen = screen
        self.api = api
        self.data = {"experts": [], "queue": [], "resources": None}
        self.selected = 0
        self.offset = 0
        self.message = "Loading dashboard…"
        self.last_refresh = 0
        self.button_hits = []
        self.history = []
        self.history_name = None
        self.train_params = {
            "steps": 1000, "lr": 3e-4, "batch": 8, "seq_len": 128,
            "resume": True, "save": 0, "log": 100, "sample": 0,
        }
        self.running = True
        try:
            curses.curs_set(0)
            curses.mousemask(curses.ALL_MOUSE_EVENTS | curses.REPORT_MOUSE_POSITION)
            curses.start_color()
            curses.use_default_colors()
            curses.init_pair(1, -1, -1)
            curses.init_pair(2, curses.COLOR_WHITE, curses.COLOR_BLUE)
            curses.init_pair(3, curses.COLOR_GREEN, -1)
            curses.init_pair(4, curses.COLOR_YELLOW, -1)
            curses.init_pair(5, curses.COLOR_RED, -1)
            curses.init_pair(6, curses.COLOR_CYAN, -1)
            screen.bkgd(" ", curses.color_pair(1))
        except curses.error:
            pass
        screen.keypad(True)
        screen.timeout(250)

    @staticmethod
    def status(expert):
        if expert.get("running"):
            return "PAUSED" if expert.get("paused") else "RUNNING"
        if expert.get("queued"):
            pos = expert.get("queue_pos")
            return f"QUEUED #{pos}" if pos else "QUEUED"
        return "IDLE"

    def dimensions(self):
        height, width = self.screen.getmaxyx()
        cols = 4 if width >= 132 else 3 if width >= 98 else 2 if width >= 64 else 1
        usable_width = max(1, width - 2)
        card_width = max(20, (usable_width - self.GAP * (cols - 1)) // cols)
        if card_width > usable_width:
            cols, card_width = 1, usable_width
        card_height = self.CARD_HEIGHT if height >= 18 else 5
        grid_top = 4 if height >= 14 else 3
        toolbar_rows = 2 if width < 88 and height >= 16 else 1
        footer_top = max(grid_top + card_height, height - 4 - toolbar_rows + 1)
        rows = max(1, (footer_top - grid_top) // card_height)
        page_size = cols * rows
        return (height, width, cols, card_width, rows, page_size, grid_top,
                footer_top, card_height, toolbar_rows)

    def safe_add(self, y, x, text, attr=None):
        height, width = self.screen.getmaxyx()
        if y < 0 or y >= height or x < 0 or x >= width:
            return
        available = width - x
        if y == height - 1:
            available -= 1
        text = str(text)[:max(0, available)]
        if not text:
            return
        try:
            self.screen.addstr(y, x, text, attr or 0)
        except curses.error:
            pass

    def fit(self, text, width):
        text = str(text)
        return text if len(text) <= width else text[:max(0, width - 1)] + "…"

    def refresh_selected_history(self):
        experts = self.data.get("experts", [])
        if not experts or not 0 <= self.selected < len(experts):
            self.history = []
            return
        name = experts[self.selected].get("name")
        if name == self.history_name:
            return
        try:
            result = self.api.get("/api/logdata?" + urlencode({"name": name, "window": "run"}))
            self.history = result.get("data", [])[-24:]
            self.history_name = name
        except ApiError:
            self.history = []

    def refresh_data(self):
        try:
            self.data = self.api.get("/api/experts")
            self.last_refresh = time.monotonic()
            self.message = "Connected"
            self.history_name = None
            self.refresh_selected_history()
        except ApiError as exc:
            self.message = f"Connection error: {exc}"

    def sparkline(self, values, width):
        if not values:
            return ""
        levels = "▁▂▃▄▅▆▇█"
        recent = values[-width:] if len(values) > width else values
        low, high = min(recent), max(recent)
        if high == low:
            return levels[0] * len(recent)
        return "".join(levels[min(7, int((value - low) / (high - low) * 7))] for value in recent)

    def draw_box(self, y, x, height, width, title, selected=False):
        if height < 3 or width < 4 or y < 0 or x < 0:
            return
        attr = curses.A_BOLD | (curses.color_pair(6) if selected else curses.color_pair(1))
        try:
            win = self.screen.derwin(height, width, y, x)
            win.attron(attr)
            win.box()
            win.attroff(attr)
            label = self.fit(title, max(1, width - 4))
            win.addstr(0, 2, f" {label} ", attr | (curses.A_REVERSE if selected else 0))
        except curses.error:
            pass

    def draw_button(self, y, x, label, action, number=None):
        text = f"[{number}] {label}" if number is not None else f"[ {label} ]"
        height, width = self.screen.getmaxyx()
        if y < 0 or y >= height or x >= width:
            return x
        if x + len(text) >= width:
            text = text[:max(0, width - x - 1)]
        self.safe_add(y, x, text, curses.A_BOLD | curses.color_pair(2))
        self.button_hits.append((y, x, min(width, x + len(text)), action))
        return x + len(text) + 1

    def draw(self):
        self.screen.erase()
        (height, width, cols, card_w, rows, page_size, grid_top, footer_top,
         card_height, toolbar_rows) = self.dimensions()
        self.button_hits = []
        if height < 12:
            self.safe_add(0, 0, "JOEBRAIN / TRAINING DASHBOARD",
                          curses.color_pair(2) | curses.A_BOLD)
            self.safe_add(2, 1, "Terminal is too short to show the dashboard.")
            self.safe_add(height - 2, 1, "Resize to at least 12 rows; Q quits.",
                          curses.A_DIM)
            self.screen.refresh()
            return
        experts = self.data.get("experts", [])
        self.selected = min(self.selected, max(0, len(experts) - 1))
        pages = max(1, (len(experts) + page_size - 1) // page_size)
        current_page = self.selected // page_size
        self.offset = current_page * page_size

        try:
            title = " JOEBRAIN / TRAINING DASHBOARD "
            self.screen.addstr(0, 0, title[:width].ljust(width), curses.color_pair(2) | curses.A_BOLD)
        except curses.error:
            pass

        res = self.data.get("resources") or {}
        summary = (f"Run {self.data.get('running_count', 0)}/{self.data.get('max_concurrent', '?')}"
                   f"  Q {len(self.data.get('queue', []))}"
                   f"  Steps {self.data.get('total_step', 0):,}"
                   f"  Avg {self.data.get('avg_loss') if self.data.get('avg_loss') is not None else '—'}")
        if res:
            summary += f"  CPU {res.get('cpu', '—')}%"
        self.safe_add(1, 1, summary, curses.A_BOLD)
        seconds = max(0, self.REFRESH_SECONDS - int(time.monotonic() - self.last_refresh))
        self.safe_add(2, 1, f"EXPERTS  •  refresh {seconds}s", curses.A_BOLD)

        for i, expert in enumerate(experts[self.offset:self.offset + page_size]):
            row, col = divmod(i, cols)
            y = grid_top + row * card_height
            x = 1 + col * (card_w + self.GAP)
            if y + card_height > footer_top or x + card_w > width:
                break
            idx = self.offset + i
            selected = idx == self.selected
            name = expert.get("name", "?")
            actual_card_width = min(card_w, width - x - 1)
            self.draw_box(y, x, card_height, actual_card_width, name, selected)
            inner = actual_card_width - 4
            status = self.status(expert)
            attr = None
            if status == "RUNNING":
                attr = curses.color_pair(3) | curses.A_BOLD
            elif status == "PAUSED":
                attr = curses.color_pair(4) | curses.A_BOLD
            elif status.startswith("QUEUED"):
                attr = curses.color_pair(6) | curses.A_BOLD
            step, target = expert.get("step", 0), expert.get("target")
            step_text = f"{step:,}" + (f"/{target:,}" if isinstance(target, int) else "")
            loss = expert.get("loss")
            loss_text = f"{loss:.4f}" if isinstance(loss, (int, float)) else "—"
            speed = expert.get("speed")
            speed_text = f"{speed:.2f}/s" if isinstance(speed, (int, float)) else "—"
            eta = expert.get("eta") or {}
            extra = f"ETA {eta['hours']}h" if eta.get("hours") is not None else f"Goal {expert.get('loss_goal', '—')}"
            self.safe_add(y + 1, x + 2, self.fit(f"Status {status}", inner), attr)
            if card_height < self.CARD_HEIGHT:
                self.safe_add(y + 2, x + 2,
                              self.fit(f"Step {step_text}  Loss {loss_text}", inner))
                self.safe_add(y + 3, x + 2,
                              self.fit(f"{speed_text}  {extra}", inner))
            else:
                self.safe_add(y + 2, x + 2, self.fit(f"Steps {step_text}", inner))
                self.safe_add(y + 3, x + 2, self.fit(f"Loss {loss_text}", inner))
                self.safe_add(y + 4, x + 2, self.fit(f"Speed {speed_text}", inner))
                self.safe_add(y + 5, x + 2, self.fit(extra, inner))
            if selected and card_height >= self.CARD_HEIGHT:
                losses = [point.get("loss") for point in self.history if isinstance(point.get("loss"), (int, float))]
                graph = self.sparkline(losses, inner - 5)
                self.safe_add(y + 6, x + 2, self.fit("Loss " + graph, inner), curses.A_BOLD)

        if not experts:
            self.safe_add(grid_top + 1, 2, "No enabled experts found.")
        if pages > 1:
            self.safe_add(footer_top - 1, 1, f"Page {current_page + 1}/{pages}")

        chosen = experts[self.selected] if experts else {}
        start_label = "Stop" if chosen.get("running") else "Remove" if chosen.get("queued") else "Start"
        pause_label = "Resume" if chosen.get("paused") else "Pause"
        actions = ((start_label, "start_stop"), (pause_label, "pause"), ("Logs", "logs"),
                   ("Chat", "chat"), ("Suite", "suite"), ("Queue", "queue_all"),
                   ("More", "more"))
        if toolbar_rows == 2:
            action_rows = ((actions[:4], 1), (actions[4:], 5))
            toolbar_top = height - 5
        else:
            action_rows = ((actions, 1),)
            toolbar_top = height - 4
        for row_index, (action_row, first_number) in enumerate(action_rows):
            x = 1
            y = toolbar_top + row_index
            for number, (label, action) in enumerate(action_row, first_number):
                x = self.draw_button(y, x, label, action, number)
                if x >= width:
                    break
        self.safe_add(height - 3, 1, "1 Start  2 Pause  3 Logs  4 Chat  5 Suite  6 Queue  7 More")
        self.safe_add(height - 2, 1, "Arrows select/page  Enter  R refresh  Mouse  Q quit", curses.A_DIM)
        if self.message:
            attr = curses.color_pair(5) if "error" in self.message.lower() else curses.A_NORMAL
            self.safe_add(height - 1, 1, self.message, attr)
        self.screen.refresh()

    def prompt(self, label, default=""):
        height, width = self.screen.getmaxyx()
        y = max(0, height - 1)
        try:
            curses.echo()
            curses.curs_set(1)
            self.screen.move(y, 0)
            self.screen.clrtoeol()
            self.screen.addstr(y, 0, self.fit(label + ": ", width - 2))
            value = self.screen.getstr(y, min(width - 1, len(label) + 2), max(1, width - len(label) - 3))
            return value.decode("utf-8", errors="replace").strip() or default
        except curses.error:
            return default
        finally:
            curses.noecho()
            try:
                curses.curs_set(0)
            except curses.error:
                pass

    def configure_training(self):
        params = dict(self.train_params)
        choice = self.prompt(
            "Steps or preset F(ast)/B(alanced)/T(horough)",
            str(params["steps"]),
        ).strip().lower()
        if choice in ("f", "fast"):
            params.update(PRESETS["fast"])
        elif choice in ("b", "balanced"):
            params.update(PRESETS["balanced"])
        elif choice in ("t", "thorough"):
            params.update(PRESETS["thorough"])
        else:
            try:
                params["steps"] = int(choice)
            except ValueError as exc:
                raise ApiError("Steps must be a positive whole number or preset") from exc
            if params["steps"] < 1:
                raise ApiError("Steps must be a positive whole number")

        edit = self.prompt("Edit advanced settings? (y/N)", "n").lower()
        if edit in ("y", "yes"):
            fields = (
                ("lr", "Learning rate"),
                ("batch", "Batch size"),
                ("seq_len", "Sequence length"),
                ("save", "Save interval (0=off)"),
                ("log", "Log interval"),
                ("sample", "Sample interval (0=off)"),
            )
            for key, label in fields:
                value = self.prompt(label, str(params[key]))
                try:
                    params[key] = float(value) if key == "lr" else int(value)
                except ValueError as exc:
                    raise ApiError(f"{label} must be a number") from exc
            resume = self.prompt("Resume existing checkpoint? (Y/n)", "y").lower()
            if resume not in ("y", "yes", "n", "no"):
                raise ApiError("Resume must be yes or no")
            params["resume"] = resume not in ("n", "no")

        if (params["steps"] < 1 or not math.isfinite(params["lr"]) or params["lr"] <= 0 or
                params["batch"] < 1 or
                params["seq_len"] < 1 or params["save"] < 0 or params["log"] < 1 or
                params["sample"] < 0):
            raise ApiError("Training settings are outside allowed ranges")
        self.train_params = params
        return params

    def show_text(self, title, content):
        height, width = self.screen.getmaxyx()
        wrapped = []
        for line in content.splitlines() or [""]:
            wrapped.extend(wrap_styled_terminal_line(line, max(10, width - 4)))
        start = 0
        while True:
            self.screen.erase()
            self.safe_add(0, 0, self.fit(title, width - 1), curses.color_pair(2) | curses.A_BOLD)
            visible = max(1, height - 3)
            for i, segments in enumerate(wrapped[start:start + visible], 1):
                x = 2
                for text, attr in segments:
                    self.safe_add(i, x, text, attr)
                    x += len(text)
            self.safe_add(height - 1, 1, "↑/↓ scroll  Enter/Q return", curses.A_DIM)
            self.screen.refresh()
            key = self.screen.getch()
            if key in (ord("q"), ord("Q"), 10, 13, 27):
                return
            if key in (curses.KEY_DOWN, ord("j")):
                start = min(max(0, len(wrapped) - visible), start + 1)
            elif key in (curses.KEY_UP, ord("k")):
                start = max(0, start - 1)

    def run_action(self, action):
        experts = self.data.get("experts", [])
        expert = experts[self.selected] if experts else None
        try:
            if action == "queue_all":
                result = self.api.post("/api/queue-all")
                self.message = f"Queued {len(result.get('queued', []))} experts"
            elif expert is None:
                self.message = "Select an expert first"
            elif action == "start_stop":
                name = expert["name"]
                if expert.get("running"):
                    self.api.post("/api/stop", {"name": name})
                    self.message = f"Stopped {name}"
                elif expert.get("queued"):
                    self.api.post("/api/dequeue", {"name": name})
                    self.message = f"Removed {name} from queue"
                else:
                    params = self.configure_training()
                    self.api.post("/api/train", {"name": name, **params})
                    self.message = f"Started or queued {name}"
            elif action == "pause":
                paused = not bool(expert.get("paused"))
                self.api.post("/api/pause", {"name": expert["name"], "paused": paused})
                self.message = f"{'Paused' if paused else 'Resumed'} {expert['name']}"
            elif action == "logs":
                self.logs(expert["name"])
            elif action == "chat":
                question = self.prompt(f"Ask {expert['name']}")
                if question:
                    chunks = []
                    self.api.post("/api/test", {"expert": expert["name"], "msg": question},
                                  on_event=lambda event: chunks.append(event.get("char", "")))
                    answer = "".join(chunks)
                    terminal_content = "You: " + question + "\n\nJoe:\n" + render_markdown_terminal(answer)
                    self.show_text(f"{expert['name']} test chat", terminal_content)
            elif action == "suite":
                events = []
                path = "/api/test-stream?" + urlencode({"name": expert["name"]})
                self.api.request(path, on_event=events.append)
                lines = []
                for event in events:
                    if event.get("question"):
                        mark = "PASS" if event.get("correct") else "FAIL"
                        lines.append(f"[{mark}] {event['question']}\nExpected: {event.get('expected', '')}\nActual: {event.get('actual', '')}")
                    if event.get("done"):
                        lines.append(f"\nResult: {event.get('correct', 0)}/{event.get('total', 0)} ({event.get('accuracy', 0)}%)")
                self.show_text(f"{expert['name']} test suite", "\n\n".join(lines) or "No test results returned.")
            elif action == "more":
                option = self.prompt("More: M move selected queued expert, C concurrency", "m").lower()
                if option in ("m", "move"):
                    if not expert or not expert.get("queued"):
                        raise ApiError("Select an expert that is currently queued")
                    direction = self.prompt("Move queue item (U)p or (D)own", "u").lower()
                    if direction not in ("u", "up", "d", "down"):
                        raise ApiError("Choose U/up or D/down")
                    delta = -1 if direction in ("u", "up") else 1
                    self.api.post("/api/queue-move", {"name": expert["name"], "delta": delta})
                    self.message = f"Moved {expert['name']} {'up' if delta < 0 else 'down'} in queue"
                elif option in ("c", "concurrency"):
                    current = self.data.get("max_concurrent", 2)
                    value = self.prompt("Maximum concurrent training jobs (1-6)", str(current))
                    try:
                        maximum = int(value)
                    except ValueError as exc:
                        raise ApiError("Concurrency must be a whole number from 1 to 6") from exc
                    if not 1 <= maximum <= 6:
                        raise ApiError("Concurrency must be from 1 to 6")
                    self.data.update(self.api.post("/api/queue", {"max_concurrent": maximum}))
                    self.message = f"Maximum concurrency set to {maximum}"
                else:
                    raise ApiError("Choose M to move a queued expert or C to set concurrency")
        except (ApiError, ValueError) as exc:
            self.message = f"Error: {exc}"
        self.refresh_data()

    def logs(self, name):
        try:
            result = self.api.get("/api/logdata?" + urlencode({"name": name, "window": "run"}))
            lines = [entry.get("raw", "") for entry in result.get("history", [])]
            for point in result.get("data", [])[-30:]:
                lines.append(f"step {point['step']}: loss {point['loss']:.5f}, lr {point['lr']:.3g}, speed {point['speed']:.2f}/s")
            self.show_text(f"{name} training log / current run", "\n".join(lines) or "No training log data yet.")
        except ApiError as exc:
            self.message = f"Error: {exc}"

    def click_action(self, y, x):
        for by, left, right, action in self.button_hits:
            if y == by and left <= x < right:
                self.run_action(action)
                return
        height, width, cols, card_w, rows, page_size, top, _, card_height, _ = self.dimensions()
        if top <= y < top + rows * card_height:
            row = (y - top) // card_height
            col = 0
            if cols > 1:
                col = min(cols - 1, max(0, (x - 1) // (card_w + self.GAP)))
            index = self.offset + row * cols + col
            if index < len(self.data.get("experts", [])):
                self.selected = index
                self.history_name = None
                self.refresh_selected_history()

    def run(self):
        self.refresh_data()
        while self.running:
            self.draw()
            key = self.screen.getch()
            experts = self.data.get("experts", [])
            _h, _w, cols, _cw, _rows, page_size, _top, _footer, _card_height, _toolbar_rows = self.dimensions()
            if key == -1:
                if time.monotonic() - self.last_refresh >= self.REFRESH_SECONDS:
                    self.refresh_data()
                continue
            if key in (ord("q"), ord("Q"), 27):
                self.running = False
            elif key in (curses.KEY_DOWN, ord("j")):
                self.selected = min(max(0, len(experts) - 1), self.selected + cols)
                self.history_name = None
                self.refresh_selected_history()
            elif key in (curses.KEY_UP, ord("k")):
                self.selected = max(0, self.selected - cols)
                self.history_name = None
                self.refresh_selected_history()
            elif key in (curses.KEY_RIGHT, ord("n"), ord("N")):
                self.selected = min(max(0, len(experts) - 1), self.selected + page_size)
                self.history_name = None
                self.refresh_selected_history()
            elif key in (curses.KEY_LEFT, ord("b"), ord("B")):
                self.selected = max(0, self.selected - page_size)
                self.history_name = None
                self.refresh_selected_history()
            elif key in (10, 13, curses.KEY_ENTER, ord("1")):
                self.run_action("start_stop")
            elif key in (ord("2"), ord("p"), ord("P")):
                self.run_action("pause")
            elif key in (ord("3"), ord("l"), ord("L")):
                self.run_action("logs")
            elif key in (ord("4"), ord("c"), ord("C")):
                self.run_action("chat")
            elif key in (ord("5"), ord("s"), ord("S")):
                self.run_action("suite")
            elif key in (ord("6"), ord("a"), ord("A")):
                self.run_action("queue_all")
            elif key in (ord("7"), ord("m"), ord("M")):
                self.run_action("more")
            elif key in (ord("r"), ord("R"), curses.KEY_RESIZE):
                self.refresh_data()
            elif key == curses.KEY_MOUSE:
                try:
                    _id, mx, my, _z, state = curses.getmouse()
                    if state & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED):
                        self.click_action(my, mx)
                except curses.error:
                    pass


def main_curses(screen, url):
    TrainingUI(screen, Api(url)).run()


def main():
    parser = argparse.ArgumentParser(description="Responsive JoeBrain training dashboard")
    parser.add_argument("--url", default=DEFAULT_URL, help="training API URL")
    parser.add_argument("--once", action="store_true", help="print one-time plain status")
    args = parser.parse_args()
    if args.once:
        try:
            data = Api(args.url).get("/api/experts")
        except ApiError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        for expert in data.get("experts", []):
            print(f"[{TrainingUI.status(expert)}] {expert.get('name')}: step={expert.get('step', 0)} loss={expert.get('loss', '—')}")
        return 0
    try:
        curses.wrapper(main_curses, args.url)
    except curses.error as exc:
        print(f"Could not start terminal UI: {exc}. Use a larger interactive terminal.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
