"""Narrow compatibility fixes for CheckML's pinned Gradio release."""

import asyncio
from functools import wraps


class _IteratorRegistry(dict):
    """Gradio's concurrent cancellation/completion cleanup is idempotent."""

    def __delitem__(self, key):
        # Both /cancel and Queue.reset_iterators check membership before
        # taking app.lock in 6.14.0. One can remove the iterator while the other
        # waits for that lock. Deleting an already-removed iterator is success;
        # ordinary indexed reads still raise KeyError as usual.
        self.pop(key, None)


def configure_gradio_cancellation() -> bool:
    """Avoid duplicate iterator deletion errors in Gradio 6.14.0 only."""
    import gradio
    from gradio.routes import App

    if gradio.__version__ != "6.14.0":
        return False
    if getattr(App.__init__, "_checkml_iterator_cleanup", False):
        return True
    original = App.__init__

    @wraps(original)
    def initialize(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.iterators = _IteratorRegistry(self.iterators)

    initialize._checkml_iterator_cleanup = True
    App.__init__ = initialize
    return True


def configure_gradio_asyncio() -> bool:
    """Avoid disposable loops in Gradio 6.14.0's synchronous queue setup.

    Python 3.10+ binds Lock/Event to a loop only when needed. Gradio's helpers
    instead create and replace an unused event loop on each call, leaving
    cleanup to garbage collection. On Spaces these can report invalid file
    descriptors from BaseEventLoop.__del__ (gradio-app/gradio#12699).
    Keep the fix scoped to the pinned release and leave real server loops and
    exception reporting alone. queueing imports its own alias of the helper.
    """
    import gradio
    from gradio import queueing, utils

    # This identifies the affected release, not the configured runtime version.
    if gradio.__version__ != "6.14.0":
        return False
    utils.safe_get_lock = asyncio.Lock
    utils.safe_get_stop_event = asyncio.Event
    queueing.safe_get_lock = asyncio.Lock
    return True
