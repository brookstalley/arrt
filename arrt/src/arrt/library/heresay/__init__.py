"""What Arrt tells Heresay, the owner's attributed claim store: the museum documents its sources read, and their searches.

The tap (`tap.py`) copies what each plugin's label marks as the plugin reads it,
and tells each labelled search with the query the museum received and what it
returned. The host marks its search calls (`calls.py`), so a record read for a
search is linked to it. The queue (`arrt.persistence.heresay_outbox`) holds each
item on disk, as the payload it will be sent as, until a sender drains it.
Nothing leaves the machine until the owner turns sending on.
"""
