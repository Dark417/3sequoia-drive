package com.sequoiadrive.localcache;

/** At most `limit` requests in any window of `windowMs` (left-open, right-closed). Both are positive. */
record Rule(long limit, long windowMs) {
    Rule {
        if (limit < 1 || windowMs < 1) {
            throw new IllegalArgumentException("limit and windowMs must be positive");
        }
    }
}
