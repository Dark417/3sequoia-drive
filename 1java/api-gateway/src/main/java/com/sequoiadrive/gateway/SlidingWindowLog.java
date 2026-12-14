package com.sequoiadrive.gateway;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Copied from local-cache (no shared module for it). Per-key request timestamps (the same algorithm as 2python's `SlidingWindowLog`). Pure: the caller passes `nowMs`; not thread-safe. */
final class SlidingWindowLog {
    private static final int FIRST_SWEEP = 64;

    private static final class Entry {
        final ArrayList<Long> stamps = new ArrayList<>(); // sorted
        long longest; // longest window seen for this key
    }

    private final Map<String, Entry> logs = new HashMap<>();
    private int ops;
    private int sweepAt = FIRST_SWEEP; // calls until the next sweep; fixed when a sweep ends, so new keys cannot push it away

    Decision recordAndAllow(String key, List<Rule> rules, long nowMs) {
        sweep(nowMs);
        if (rules.isEmpty()) {
            return Decision.ALLOWED;
        }
        long longest = 0;
        for (Rule r : rules) {
            longest = Math.max(longest, r.windowMs());
        }
        Entry entry = logs.computeIfAbsent(key, k -> new Entry()); // never left empty: an empty log always allows and records below
        List<Long> stamps = entry.stamps;
        drop(stamps, nowMs - longest);
        entry.longest = longest;
        long retry = 0;
        for (Rule rule : rules) {
            int start = upperBound(stamps, nowMs - rule.windowMs()); // stamps[start:] are inside this window
            long count = stamps.size() - start;
            if (count >= rule.limit()) {
                // The request passes once count - limit + 1 stamps have left; the last of those leaves at stamp + window.
                long leaving = stamps.get((int) (start + count - rule.limit()));
                retry = Math.max(retry, Math.max(leaving + rule.windowMs() - nowMs, 1));
            }
        }
        if (retry != 0) {
            return new Decision(false, retry);
        }
        stamps.add(upperBound(stamps, nowMs), nowMs);
        return Decision.ALLOWED;
    }

    int keyCount() {
        return logs.size();
    }

    /** Every `sweepAt` calls drop expired stamps of every key and delete empty keys (amortised O(1)). */
    private void sweep(long nowMs) {
        ops++;
        if (ops < sweepAt) {
            return;
        }
        ops = 0;
        logs.values().removeIf(e -> {
            drop(e.stamps, nowMs - e.longest);
            return e.stamps.isEmpty();
        });
        sweepAt = Math.max(logs.size(), FIRST_SWEEP);
    }

    /** Removes every stamp <= limit. */
    private static void drop(List<Long> stamps, long limit) {
        stamps.subList(0, upperBound(stamps, limit)).clear();
    }

    /** Index of the first stamp greater than `value` (Python's bisect_right). */
    private static int upperBound(List<Long> stamps, long value) {
        int lo = 0;
        int hi = stamps.size();
        while (lo < hi) {
            int mid = (lo + hi) >>> 1;
            if (stamps.get(mid) <= value) {
                lo = mid + 1;
            } else {
                hi = mid;
            }
        }
        return lo;
    }
}
