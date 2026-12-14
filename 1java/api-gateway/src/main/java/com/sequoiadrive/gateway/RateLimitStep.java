package com.sequoiadrive.gateway;

import jakarta.servlet.http.HttpServletRequest;

/** Step 4 of a request: whose request is this, and may it pass (Design Doc 4.9; 2python api_gateway/ratelimit.py). */
final class RateLimitStep {
    private RateLimitStep() {}

    /** Counter key and policy name. */
    record Key(String key, String policy) {}

    /** A valid token's subject, else the peer address; X-Forwarded-For can be forged, so it is never read. */
    static Key clientKey(String sub, String peer) {
        if (sub != null && !sub.isEmpty()) {
            return new Key("user:" + sub, "user");
        }
        return new Key("ip:" + (peer == null ? "unknown" : peer), "anonymous");
    }

    /** Seconds for Retry-After: ceil(ms / 1000), at least 1. */
    static long retryAfterSeconds(long retryAfterMs) {
        return Math.max(1, Math.ceilDiv(retryAfterMs, 1000));
    }

    /** The decision for this request; an allowed request is counted. */
    static Decision decide(RateLimitCounterStore store, PolicyProvider policies, String sub, HttpServletRequest request) {
        return decide(store, policies, sub, request.getRemoteAddr());
    }

    static Decision decide(RateLimitCounterStore store, PolicyProvider policies, String sub, String peer) {
        Key k = clientKey(sub, peer);
        return store.recordAndAllow(k.key(), policies.get(k.policy()).rules());
    }
}
