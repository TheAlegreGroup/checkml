"""Distinguish a native deferred-delivery notice from application exceptions."""


def is_deferred_resize_notification(engine, message, stack):
    # WebKit reports this browser-generated ErrorEvent through pageerror, with
    # no exception stack. An actual JS exception (even with this text) must fail.
    return (
        engine == "webkit"
        and message == "ResizeObserver loop completed with undelivered notifications."
        and stack == ""
    )
