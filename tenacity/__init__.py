def retry(*args, **kwargs):
    # simple no-op decorator that just returns the function unchanged
    def _decorator(f):
        return f
    return _decorator


def stop_after_attempt(n):
    return lambda: None


def wait_exponential(*args, **kwargs):
    return lambda: None
