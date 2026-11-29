"""What Arrt tells Heresay, the owner's attributed claim store: the museum documents its sources read.

The tap (`tap.py`) copies what each plugin's label marks as the plugin reads it,
and the queue (`arrt.persistence.heresay_outbox`) holds each copy on disk, as the payload it will be
sent as, until a sender drains it. Nothing leaves the machine until the owner
turns sending on.
"""
