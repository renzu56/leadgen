"""Tiny local stub so the former Eel desktop core can be imported on Render."""

def init(*args, **kwargs):
    return None


def expose(func=None, *args, **kwargs):
    if func is None:
        def decorator(f):
            return f
        return decorator
    return func


def start(*args, **kwargs):
    return None


def add_log(*args, **kwargs):
    return None


def update_progress(*args, **kwargs):
    return None


def display_results(*args, **kwargs):
    return None
