#!/usr/bin/env python3
"""
Terminal chat client for Joe Brain.

Usage:
    python3 terminal_chat.py

The server must already be running (python3 server.py).
"""

import json
import sys
import threading
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from training_cli import render_markdown_terminal

SERVER = "http://localhost:9090"


class ThinkingIndicator:
    FRAMES = (
        "     .:.\n    :::::\n     .:.\n     .°:°.",
        "   •°•\n :: ::\n  •.•",
    )

    def __init__(self):
        self.enabled = sys.stdout.isatty()
        self.stop_event = threading.Event()
        self.thread = None

    def __enter__(self):
        if self.enabled:
            sys.stdout.write("\033[s")
            self.thread = threading.Thread(target=self._animate, daemon=True)
            self.thread.start()
        return self

    def _animate(self):
        index = 0
        while not self.stop_event.is_set():
            sys.stdout.write("\033[u\033[J" + self.FRAMES[index] + "\n")
            sys.stdout.flush()
            index = (index + 1) % len(self.FRAMES)
            self.stop_event.wait(0.65)

    def __exit__(self, _exc_type, _exc_value, _traceback):
        if self.enabled:
            self.stop_event.set()
            if self.thread is not None:
                self.thread.join()
            sys.stdout.write("\033[u\033[J")
            sys.stdout.flush()
        return False


def send_message(msg, history):
    """
    Send a message to Joe, streaming the reply.
    Returns the full reply string.
    """
    payload = {
        "msg": msg,
        "history": history,          # list of [role, text] pairs
        "temperature": 1.0,          # you can tweak
        "max_new": 400,
        "top_k": 7,
    }

    request = Request(
        f"{SERVER}/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    chunks = []
    try:
        with ThinkingIndicator():
            with urlopen(request, timeout=60) as response:
                for raw_line in response:
                    line = raw_line.decode("utf-8", errors="replace").strip()
                    if not line.startswith("data:"):
                        continue
                    try:
                        data = json.loads(line[5:].strip())
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(data, dict):
                        continue
                    if data.get("error"):
                        print(f"\n⚠️  Error from server: {data['error']}\n")
                        return ""
                    if "char" in data:
                        chunks.append(data["char"])
                    elif data.get("done"):
                        chunks = [data.get("reply", "".join(chunks))]
                        break
    except (HTTPError, URLError, TimeoutError, OSError) as e:
        print(f"\n⚠️  Error communicating with server: {e}\n")
        return ""

    reply = "".join(chunks).strip()
    print("\nJoe:")
    print(render_markdown_terminal(reply))
    print()
    return reply

def main():
    print()
    print("   •°•")
    print(" :: ::")
    print("  •.•")
    print("Joe Brain")
    print()
    print("Type your message and press Enter.  Type 'quit' or Ctrl‑C to exit.\n")

    history = []   # will hold alternating [role, text] pairs

    while True:
        try:
            print ("  ______________________________________________")
            print ("〔                                              〕")
            print ("  ‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾‾")
            msg = input("> ").strip()
        except KeyboardInterrupt:
            print("\nGoodbye!")
            break
        except EOFError:
            print("\nGoodbye!")
            break

        if not msg:
            continue
        if msg.lower() in ("quit", "exit"):
            print("\nGoodbye!")
            break

        try:
            reply = send_message(msg, history)
        except KeyboardInterrupt:
            print("\n\nGoodbye!")
            break
        if reply:
            history.append(["user", msg])
            history.append(["joe", reply])

if __name__ == "__main__":
    main()
