"""Run one of the client's own modules under node and read back what it answers.

For the modules of `static/core/` that are pure functions over plain values, where a
browser would add its download and nothing else. It uses whatever `node` is on the
machine: a test that calls this carries `NEEDS_NODE`, which skips without one.
"""

import json
import shutil
import subprocess

import pytest

from arrt.http.pages import STATIC_DIR

NEEDS_NODE = [
    pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed; this check is opportunistic"),
    pytest.mark.uncacheable("runs the shipped client's JavaScript under node: the child process is what is tested"),
]


def answer(module: str, expression: str, given: object = None) -> object:
    """What `expression` comes to, with the module's exports as `m` and `given` as `given`.

    `given` goes in on standard input, so a list of thousands is no longer a command
    line than a list of one.
    """
    driver = f"""
        import {{ readFileSync }} from "node:fs";
        const m = await import({json.dumps((STATIC_DIR / module).as_uri())});
        const given = JSON.parse(readFileSync(0, "utf8"));
        process.stdout.write(JSON.stringify({expression}));
    """
    ran = subprocess.run(  # noqa: S603 -- a fixed argv over a repo file
        ["node", "--input-type=module", "--eval", driver],  # noqa: S607 -- whatever node is on PATH, skipped without one
        input=json.dumps(given),
        capture_output=True,
        text=True,
        check=False,
    )
    assert ran.returncode == 0, f"{module} could not be run:\n{ran.stderr}"
    return json.loads(ran.stdout)
