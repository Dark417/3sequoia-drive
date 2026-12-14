package com.sequoiadrive.gateway;

/** dev: one address (the ALB or the ECS service name); the ALB does the health checks. */
final class AwsAlbPassthroughBalancer implements UpstreamBalancer {
    private final String url;

    AwsAlbPassthroughBalancer(String url) {
        if (url == null) {
            throw new IllegalStateException("aws_alb_passthrough needs GATEWAY_UPSTREAM_URL");
        }
        this.url = url;
    }

    @Override
    public String pick(String exclude) {
        return url.equals(exclude) ? null : url;
    }

    @Override
    public void markDown(String upstream) {
    }
}
