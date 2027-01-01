"""Save files so that there is never half of one.

A file is written next to its place first, and only put there when it is complete. If something
stops before that, what was there stays as it was.
"""

from contextlib import contextmanager


@contextmanager
def new_file(file):
    """Give a file to write to, which then replaces the one that is there."""
    file.parent.mkdir(parents=True, exist_ok=True)
    unfinished = file.with_name(file.name + ".tmp")
    unfinished.unlink(missing_ok=True)  # from a run that was stopped
    try:
        yield unfinished
        unfinished.replace(file)
    finally:
        unfinished.unlink(missing_ok=True)


def save_text(file, content):
    with new_file(file) as unfinished:
        unfinished.write_text(content, encoding="utf-8")
