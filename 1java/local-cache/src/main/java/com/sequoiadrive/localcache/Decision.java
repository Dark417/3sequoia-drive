package com.sequoiadrive.localcache;

/** `retryAfterMs` is 0 when allowed; otherwise the earliest wait (at least 1 ms) after which the request would pass. */
record Decision(boolean allowed, long retryAfterMs) {
    static final Decision ALLOWED = new Decision(true, 0);
}
