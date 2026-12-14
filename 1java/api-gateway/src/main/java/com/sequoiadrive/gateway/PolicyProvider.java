package com.sequoiadrive.gateway;

import java.util.Map;
import java.util.function.Consumer;

/** Where rate-limit policies come from (Design Doc 4.9): read from memory per request, fed by an adapter. */
interface PolicyProvider {
    /** The named policy; IllegalStateException if there is none. */
    Policy get(String name);

    /** An adapter (file now; etcd / ZooKeeper in P8) reaches the store only through this: the whole set, first at once, then on change. */
    interface Adapter {
        void watch(Consumer<Map<String, Policy>> callback);

        void close();
    }

    /** The policies in use; `replace` swaps the whole map in one volatile write, so reads need no lock. */
    final class InMemory implements PolicyProvider {
        private volatile Map<String, Policy> policies = Map.of();

        void replace(Map<String, Policy> next) {
            policies = Map.copyOf(next);
        }

        @Override
        public Policy get(String name) {
            Policy p = policies.get(name);
            if (p == null) {
                throw new IllegalStateException("no rate-limit policy '" + name + "'");
            }
            return p;
        }
    }
}
