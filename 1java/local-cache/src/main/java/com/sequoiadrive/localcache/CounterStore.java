package com.sequoiadrive.localcache;

import java.util.List;
import java.util.concurrent.locks.ReentrantLock;
import java.util.function.LongSupplier;

/** A lock around a `SlidingWindowLog`; check and record are one step. `clock` returns this process's time in ms. */
final class CounterStore {
    private final LongSupplier clock;
    private final SlidingWindowLog log = new SlidingWindowLog();
    private final ReentrantLock lock = new ReentrantLock(); // not `synchronized`: that pins a virtual thread's carrier on Java 21

    CounterStore(LongSupplier clock) {
        this.clock = clock;
    }

    Decision recordAndAllow(String key, List<Rule> rules) {
        lock.lock();
        try {
            return log.recordAndAllow(key, rules, clock.getAsLong());
        } finally {
            lock.unlock();
        }
    }
}
