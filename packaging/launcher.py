"""Entry script for the packaged application."""

import sys


def explain(text: str) -> None:
    """Qt itself may be what is missing, so use what the system offers."""
    if sys.platform == "win32":
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, "DNS Inspector could not start", 0x10)
    elif sys.stderr:
        sys.stderr.write(text + "\n")


if sys.argv[1:2] == ["--write-hosts"]:
    # The helper that saves the Hosts file with administrator rights. It loads nothing else.
    from dns_inspector.platform.hosts_writer import run_helper

    sys.exit(run_helper(sys.argv[2:]))

try:
    from dns_inspector.main import main
except ImportError as exc:
    explain(f"A part of the application is missing or damaged. Install it again.\n\n{exc}")
    sys.exit(1)

sys.exit(main())
