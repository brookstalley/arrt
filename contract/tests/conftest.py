"""Every git child this suite starts reads nothing of the machine it runs on.

The tests build a repository in a temporary directory and the tool under test runs git
on it, as a child process. A child that read the machine's own configuration or the
time now would give a result that differs by machine and by moment, which a test runner
cannot replay. Set once, here, the isolation reaches the tests' git and the tool's
alike, since the tool starts git with the environment it was given:

- no system or global configuration, no system attributes, and no ignore or attributes
  file under the user's configuration directory;
- the author and the committer, and the instant each acted, fixed, so a commit and a
  tag the tests make are the same bytes on every machine;
- only the `file` transport.

None of it reads anything: it is set at import so that it holds for every test.
"""

import os

os.environ.update(
    {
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
)
