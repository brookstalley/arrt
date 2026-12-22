"""The browser client's JSON routes, one module per resource.

Each module holds its resource's handlers and the shaping only they use; what two
resources shape alike is in `shapes`, and what every module needs is in `common`.
A module's `router` is not mounted anywhere: `arrt.http.api` assembles them into the
one router the application includes, in the order FastAPI matches them in.

A name one module imports from another is public in the module that defines it: no
module imports another's underscore name, and no module imports a sibling resource
at all. A module may bind what it imports under a private name of its own
(`services_of as _services`). `tests/unit/test_route_table.py` holds both rules.
"""
