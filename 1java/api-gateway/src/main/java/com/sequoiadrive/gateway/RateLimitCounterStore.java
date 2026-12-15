package com.sequoiadrive.gateway;

import java.util.List;
import java.util.function.LongSupplier;

/** Where the counters live. Check and record are one atomic step. In this process, {@link LocalCacheCounterStore}, and in P8
 * a Redis store; every store passes CounterStoreContractTest. */
interface RateLimitCounterStore {
    Decision recordAndAllow(String key, List<Rule> rules);

    /** A lock around a {@link SlidingWindowLog} in this process; `clockMs` returns the current time in ms (monotonic). */
    final class InProcess implements RateLimitCounterStore {
        private final LongSupplier clockMs;
        private final SlidingWindowLog log = new SlidingWindowLog();

        InProcess(LongSupplier clockMs) {
            this.clockMs = clockMs;
        }

        @Override
        public synchronized Decision recordAndAllow(String key, List<Rule> rules) {
            return log.recordAndAllow(key, rules, clockMs.getAsLong());
        }
    }
}
