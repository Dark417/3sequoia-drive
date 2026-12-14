package com.sequoiadrive.gateway;

import java.util.List;

/** The counters in the `local-cache` service (GATEWAY_RL_STORE=local_cache): fail open, 5 s cool-down, one probe. */
final class LocalCacheCounterStore implements RateLimitCounterStore {
    private final LocalCacheClient client;

    LocalCacheCounterStore(LocalCacheClient client) {
        this.client = client;
    }

    @Override
    public Decision recordAndAllow(String key, List<Rule> rules) {
        LocalCacheClient.Result r = client.record(key,
                rules.stream().map(rule -> new LocalCacheClient.Rule(rule.limit(), rule.windowMs())).toList());
        return r.allowed() ? Decision.ALLOWED : new Decision(false, Math.max(1, r.retryAfterMs()));
    }
}
