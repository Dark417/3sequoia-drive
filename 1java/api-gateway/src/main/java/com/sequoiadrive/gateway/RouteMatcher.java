package com.sequoiadrive.gateway;

/** Step 1 of a request: is this method and path served at all (Design Doc 4.9); 2python's api_gateway.routing. */
interface RouteMatcher {
    enum Route {
        PROXY, // forward to an upstream
        HEALTHZ // answered by api-gateway itself
    }

    /** null means 404. */
    Route match(String method, String path);
}
