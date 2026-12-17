from pathlib import Path
import subprocess
from unittest.mock import patch

import bridge.serve_dashboard as dashboard


def test_dashboard_git_helper_disables_optional_index_writes() -> None:
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0, "main\n", "")

    with patch.object(dashboard.subprocess, "run", side_effect=fake_run):
        assert dashboard._git("status", "--porcelain", cwd=Path("/tmp")) == "main"

    assert len(calls) == 1
    command, kwargs = calls[0]
    assert "--no-optional-locks" in command
    assert kwargs.get("shell", False) is False
    assert kwargs["env"]["GIT_OPTIONAL_LOCKS"] == "0"
    assert kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert kwargs["env"]["GIT_CONFIG_NOSYSTEM"] == "1"
    assert kwargs["env"]["GIT_CONFIG_GLOBAL"] == "/dev/null"
