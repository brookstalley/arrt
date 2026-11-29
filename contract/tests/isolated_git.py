"""Git that reads nothing of the machine it runs on, for the repositories a test makes in a temporary directory.

The freeze tests build a repository under `tmp_path` and the tool under test runs git on it as a
child process. A child that read the machine's own configuration or the time now would give a result
that differs by machine and by moment, which a test runner cannot replay. So that child runs in this
environment:

- no system or global configuration, no system attributes, and no ignore or attributes file under
  the user's configuration directory;
- the author and the committer, and the instant each acted, fixed, so a commit and a tag the tests
  make are the same bytes on every machine;
- only the `file` transport.

**Only for a repository a test made.** This checkout's own history (`release_tags`, which asks the
real repository for the real tags) is read as the machine configures git: a checkout owned by
another user needs the machine's `safe.directory`, and the point of that test is the real tags.
`tests/repository.py`'s `git_in` is the same rule for the root suite.
"""

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Final
from unittest import mock

ISOLATED: Final[dict[str, str]] = {
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_ATTR_NOSYSTEM": "1",
    "XDG_CONFIG_HOME": os.devnull,
    "GIT_ALLOW_PROTOCOL": "file",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.invalid",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.invalid",
    "GIT_AUTHOR_DATE": "@0 +0000",
    "GIT_COMMITTER_DATE": "@0 +0000",
}


def environment() -> dict[str, str]:
    """This process's environment with git's isolation laid over it, for a child a test starts itself."""
    return {**os.environ, **ISOLATED}


@contextmanager
def isolated() -> Iterator[None]:
    """For the length of the block, every git child this process starts, the tool's included, runs isolated."""
    with mock.patch.dict(os.environ, ISOLATED):
        yield
