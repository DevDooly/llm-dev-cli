"""Native double-click opens the browser. Zipapps keep their terminal entry point."""

import sys

from llm_dev.cli import main

if __name__ == "__main__":
    args = sys.argv[1:]
    if getattr(sys, "frozen", False) and not args:
        args = ["view", "--choose", "--open", "--port", "0"]
    raise SystemExit(main(args))
