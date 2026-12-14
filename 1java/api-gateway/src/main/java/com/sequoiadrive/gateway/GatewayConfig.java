package com.sequoiadrive.gateway;

import java.time.Clock;
import java.util.Arrays;
import java.util.List;
import org.springframework.boot.web.embedded.tomcat.TomcatServletWebServerFactory;
import org.springframework.boot.web.server.WebServerFactoryCustomizer;
import org.springframework.boot.web.servlet.ServletRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;

/** Binds the edge once from the environment (Tasks 5.1: GATEWAY_ROUTER_STRATEGY, GATEWAY_LB_STRATEGY,
 * GATEWAY_UPSTREAMS or GATEWAY_UPSTREAM_URL, JWT_SECRET). */
@Configuration
class GatewayConfig {
    @Bean
    Edge edge(Environment env, UpstreamBalancer balancer) {
        return new Edge(router(env.getProperty("GATEWAY_ROUTER_STRATEGY", "naive_prefix")), balancer, Edge.forwardClient(),
                tokenVerifier(env.getProperty("JWT_SECRET"), Clock.systemUTC()), Edge.UPSTREAM_TIMEOUT);
    }

    /** Started here, stopped with the context; the health checks run only for naive_round_robin. */
    @Bean(destroyMethod = "stop")
    UpstreamBalancer balancer(Environment env) {
        UpstreamBalancer balancer = balancer(env.getProperty("GATEWAY_LB_STRATEGY", "naive_round_robin"),
                env.getProperty("GATEWAY_UPSTREAMS"), env.getProperty("GATEWAY_UPSTREAM_URL"));
        balancer.start();
        return balancer;
    }

    // [SWITCH: ROUTER] GATEWAY_ROUTER_STRATEGY=naive_prefix|aws_passthrough
    static RouteMatcher router(String strategy) {
        return switch (strategy) {
            case "naive_prefix" -> new NaivePrefixRouter();
            case "aws_passthrough" -> new AwsPassthroughRouter();
            default -> throw new IllegalStateException("unknown GATEWAY_ROUTER_STRATEGY '" + strategy + "'");
        };
    }

    // [SWITCH: LOAD_BALANCER] GATEWAY_LB_STRATEGY=naive_round_robin|aws_alb_passthrough
    static UpstreamBalancer balancer(String strategy, String listed, String url) {
        return switch (strategy) {
            case "naive_round_robin" -> new NaiveRoundRobinBalancer(upstreams(listed, url), NaiveRoundRobinBalancer.healthClient());
            case "aws_alb_passthrough" -> new AwsAlbPassthroughBalancer(single(url));
            default -> throw new IllegalStateException("unknown GATEWAY_LB_STRATEGY '" + strategy + "'");
        };
    }

    // Java/Spring-specific: the edge is one servlet on "/*"; Spring MVC's DispatcherServlet on "/" never sees a request.
    @Bean
    ServletRegistrationBean<EdgeServlet> edgeServlet(Edge edge) {
        ServletRegistrationBean<EdgeServlet> registration = new ServletRegistrationBean<>(new EdgeServlet(edge), "/*");
        registration.setName("edge");
        return registration;
    }

    @Bean
    WebServerFactoryCustomizer<TomcatServletWebServerFactory> tomcatCustomizer() {
        return GatewayConfig::customize;
    }

    // Java/Spring-specific: Tomcat answers TRACE with its own 405 unless allowed; the edge answers it with its 404.
    static void customize(TomcatServletWebServerFactory factory) {
        factory.addConnectorCustomizers(connector -> connector.setAllowTrace(true));
    }

    /** GATEWAY_UPSTREAMS (comma separated), else [GATEWAY_UPSTREAM_URL]; no trailing slashes; empty when neither is set. */
    static List<String> upstreams(String listed, String url) {
        List<String> all = listed == null ? List.of() : Arrays.stream(listed.split(","))
                .map(GatewayConfig::clean).filter(u -> !u.isEmpty()).toList();
        String one = single(url);
        return !all.isEmpty() ? all : (one == null ? List.of() : List.of(one));
    }

    private static String single(String url) {
        String u = url == null ? "" : clean(url);
        return u.isEmpty() ? null : u;
    }

    /** JWT_SECRET of at least 32 characters, as 2python's load_secret; unset, empty or shorter: refuse to start. */
    static TokenVerifier tokenVerifier(String secret, Clock clock) {
        if (secret == null || secret.codePointCount(0, secret.length()) < HmacTokenVerifier.MIN_SECRET_LENGTH) {
            throw new IllegalStateException("JWT_SECRET must be set to a string of at least "
                    + HmacTokenVerifier.MIN_SECRET_LENGTH + " characters");
        }
        return new HmacTokenVerifier(secret, clock);
    }

    private static String clean(String url) {
        String u = url.strip();
        while (u.endsWith("/")) {
            u = u.substring(0, u.length() - 1);
        }
        return u;
    }
}
