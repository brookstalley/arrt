"""The client knows the whole collection by the name the server gave it.

*All works*, the theme an install begins with and every kept work joins, is nobody's show,
and the Themes screens present it as the collection. Nothing in a theme's answer says it is
that one, so the client goes by its name (`screens/theme.js`), which is the server's to give
(`persistence/migrations.py`): were either renamed alone, the collection would be dressed as
an exhibition, with an invitation to write its wall text.
"""

import re

from arrt.http.pages import STATIC_DIR
from arrt.persistence.migrations import DEFAULT_THEME_NAME


def test_the_client_and_the_server_call_the_whole_collection_the_same_thing():
    source = (STATIC_DIR / "screens" / "theme.js").read_text(encoding="utf-8")

    assert re.findall(r'const WHOLE_COLLECTION = "([^"]*)";', source) == [DEFAULT_THEME_NAME]
