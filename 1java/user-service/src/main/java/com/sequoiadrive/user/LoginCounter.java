package com.sequoiadrive.user;

import com.sequoiadrive.common.LocalCacheClient;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;
import java.util.function.LongSupplier;

/** Counts login attempts per key; one atomic check-and-record. A refused attempt is not recorded. */
interface LoginCounter {
    boolean allow(String key);

    /** One sliding-window rule: at most `limit` attempts within `windowMs`. */
    record Rule(int limit, long windowMs) {}

    /** local-cache through the shared client: fail open, 5 s cool-down, one probe (see {@link LocalCacheClient}). */
    final class LocalCache implements LoginCounter {
        private final LocalCacheClient client;
        private final List<LocalCacheClient.Rule> rules;

        LocalCache(LocalCacheClient client, List<Rule> rules) {
            this.client = client;
            this.rules = rules.stream().map(r -> new LocalCacheClient.Rule(r.limit(), r.windowMs())).toList();
        }

        @Override
        public boolean allow(String key) {
            return client.record(key, rules).allowed();
        }
    }

    /** Counters in this process, when LOCAL_CACHE_URL is unset (2python: InProcessCounterStore). `clockMs` is monotonic. */
    final class InProcess implements LoginCounter {
        private final List<Rule> rules;
        private final LongSupplier clockMs;
        private final long longestWindow;
        private final Map<String, ArrayDeque<Long>> log = new HashMap<>();
        private int sweepAt = 1024;

        InProcess(List<Rule> rules, LongSupplier clockMs) {
            this.rules = List.copyOf(rules);
            this.clockMs = clockMs;
            this.longestWindow = rules.stream().mapToLong(Rule::windowMs).max().orElse(0);
        }

        @Override
        public synchronized boolean allow(String key) {
            long now = clockMs.getAsLong();
            ArrayDeque<Long> hits = log.computeIfAbsent(key, k -> new ArrayDeque<>());
            while (!hits.isEmpty() && hits.peekFirst() <= now - longestWindow) {
                hits.pollFirst();
            }
            for (Rule r : rules) {
                long inWindow = hits.stream().filter(t -> t > now - r.windowMs()).count();
                if (inWindow >= r.limit()) {
                    return false;
                }
            }
            hits.addLast(now);
            if (log.size() >= sweepAt) { // keys nobody asks for again are dropped once their window has passed
                for (Iterator<ArrayDeque<Long>> it = log.values().iterator(); it.hasNext(); ) {
                    ArrayDeque<Long> h = it.next();
                    if (h.isEmpty() || h.peekLast() <= now - longestWindow) {
                        it.remove();
                    }
                }
                sweepAt = Math.max(1024, log.size() * 2);
            }
            return true;
        }
    }
}
