"""Run the hosted acceptance suite without the caller's credentials or state."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main() -> int:
    with TemporaryDirectory(prefix="usage-limits-hosted-") as home:
        result = subprocess.run(
            [sys.executable, "-m", "pytest", "-m", "not live", *sys.argv[1:]],
            cwd=Path(__file__).resolve().parents[1],
            env={
                "HOME": home,
                "PATH": os.environ["PATH"],
                "LANG": "C.UTF-8",
                "XDG_CONFIG_HOME": str(Path(home) / ".config"),
                "XDG_DATA_HOME": str(Path(home) / ".local/share"),
                "XDG_STATE_HOME": str(Path(home) / ".local/state"),
                "XDG_CACHE_HOME": str(Path(home) / ".cache"),
            },
            check=False,
        )
        return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
