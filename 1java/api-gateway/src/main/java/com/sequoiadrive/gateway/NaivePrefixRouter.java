package com.sequoiadrive.gateway;

/** local: an explicit route table. */
final class NaivePrefixRouter implements RouteMatcher {
    @Override
    public Route match(String method, String path) {
        if (method.equals("POST") && path.equals("/graphql")) {
            return Route.PROXY;
        }
        if (method.equals("GET") && path.equals("/healthz")) {
            return Route.HEALTHZ;
        }
        return null;
    }
}
