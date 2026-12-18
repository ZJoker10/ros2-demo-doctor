"""Error types shared by the checker."""


class InputError(Exception):
    """Checklist, path, format, or repro input is invalid."""


class RunError(Exception):
    """The check could not be evaluated."""
