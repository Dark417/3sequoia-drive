package com.sequoiadrive.gateway;

/** Step 5 of a request: which upstream replica answers it (Design Doc 4.9); 2python's api_gateway.balancing. */
interface UpstreamBalancer {
    /** The base URL to use next (never {@code exclude}), or null when no upstream is usable. */
    String pick(String exclude);

    /** A connection to {@code upstream} could not be made. */
    void markDown(String upstream);

    default void start() {
    }

    default void stop() {
    }
}
