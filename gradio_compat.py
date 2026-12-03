"""Narrow compatibility fixes for CheckML's pinned Gradio release."""

import asyncio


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
