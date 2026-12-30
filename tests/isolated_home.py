"""Run a test assertion in a child process with its own home and settings."""

import os
import subprocess
import sys
from pathlib import Path


def run_in_home(
    home: Path,
    module: str,
    function: str,
    *args: str,
    environment: dict[str, str] | None = None,
) -> None:
    """Execute a test assertion with fresh settings and no ambient credentials."""
    root = Path(__file__).resolve().parents[1]
    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "PYTHONPATH": str(root / "src"),
    }
    if environment is not None:
        env.update(environment)
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import importlib, sys; getattr(importlib.import_module(sys.argv[1]), sys.argv[2])(*sys.argv[3:])",
            module,
            function,
            *args,
        ],
        cwd=root,
        env=env,
        check=True,
        timeout=20,
    )
