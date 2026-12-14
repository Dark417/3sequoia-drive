package com.sequoiadrive.gateway;

import java.time.Clock;
import java.util.Arrays;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.web.embedded.tomcat.TomcatServletWebServerFactory;
import org.springframework.boot.web.server.WebServerFactoryCustomizer;
import org.springframework.boot.web.servlet.ServletRegistrationBean;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.core.env.Environment;

/** Binds the edge once from the environment (Tasks 5.1: GATEWAY_UPSTREAMS or GATEWAY_UPSTREAM_URL, JWT_SECRET). */
@Configuration
class GatewayConfig {
    private static final Logger log = LoggerFactory.getLogger(GatewayConfig.class);

    @Bean
    Edge edge(Environment env) {
        return new Edge(upstream(env.getProperty("GATEWAY_UPSTREAMS"), env.getProperty("GATEWAY_UPSTREAM_URL")),
                Edge.forwardClient(), tokenVerifier(env.getProperty("JWT_SECRET"), Clock.systemUTC()), Edge.UPSTREAM_TIMEOUT);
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

    /** The first of GATEWAY_UPSTREAMS (comma separated), else GATEWAY_UPSTREAM_URL; no trailing slash; null when neither is set. */
    static String upstream(String listed, String url) {
        String first = listed == null ? null : Arrays.stream(listed.split(","))
                .map(GatewayConfig::clean).filter(u -> !u.isEmpty()).findFirst().orElse(null);
        String single = url == null ? "" : clean(url);
        return first != null ? first : (single.isEmpty() ? null : single);
    }

    /**
     * JWT_SECRET of at least 32 characters, as 2python's load_secret. Shorter or empty: refuse to start. Unset: start, and treat
     * every token as invalid (nobody is signed in), because `scripts/dev.py` does not pass JWT_SECRET to the Java edge before
     * P4-F4-T3 wires it; once it does, an unset secret refuses to start too.
     */
    static TokenVerifier tokenVerifier(String secret, Clock clock) {
        if (secret == null) {
            log.warn("JWT_SECRET is not set: every token is treated as invalid");
            return token -> null;
        }
        if (secret.codePointCount(0, secret.length()) < HmacTokenVerifier.MIN_SECRET_LENGTH) {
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
