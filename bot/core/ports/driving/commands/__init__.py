"""Commands: driving ports for the use cases that change something.

A command changes the database through the write side (SQLAlchemy), and
returns at most what the caller needs to reply: SubmitNugget the new nugget's
ID, ShowNextNugget the ID of the nugget to show. The caller then asks a query
for anything it has to display.
"""
