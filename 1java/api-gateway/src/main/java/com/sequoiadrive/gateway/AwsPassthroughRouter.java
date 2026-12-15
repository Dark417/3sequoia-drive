package com.sequoiadrive.gateway;

/** dev: no table; the ALB listener rules decide which paths reach us. */
final class AwsPassthroughRouter implements RouteMatcher {
    @Override
    public Route match(String method, String path) {
        return Route.PROXY;
    }
}
