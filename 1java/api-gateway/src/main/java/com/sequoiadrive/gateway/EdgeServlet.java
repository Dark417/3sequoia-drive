package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;

import jakarta.servlet.DispatcherType;
import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.math.BigInteger;
import java.net.ConnectException;
import java.net.URI;
import java.net.http.HttpConnectTimeoutException;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.net.http.HttpTimeoutException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/**
 * api-gateway: route, size, identity, rate limit, then forward to graphql-gateway (Design Doc 4.9 steps 1 to 5). Every answer the edge makes itself is byte for byte 2python's (Tasks 5.2), checked by vectors.
 */
// Java/Spring-specific: a plain servlet on "/*" (not Spring MVC), so every method and path, TRACE and made-up ones
// included, reaches this code and no framework answers 405, 501 or a trace echo of its own.
final class EdgeServlet extends HttpServlet {
    static final int MAX_BODY_BYTES = 100 * 1024;
    private static final BigInteger MAX_DECLARED = BigInteger.valueOf(MAX_BODY_BYTES);
    // 2python: only these reach the upstream, plus a valid authorization and a request id.
    private static final String[] PASSED_ON = {"content-type", "accept"};

    private final transient Edge edge;

    EdgeServlet(Edge edge) {
        this.edge = edge;
    }

    @Override
    protected void service(HttpServletRequest request, HttpServletResponse response) throws IOException {
        if (request.getDispatcherType() == DispatcherType.ERROR) { // an exception escaped: Starlette's plain 500
            write(response, 500, "text/plain; charset=utf-8", "Internal Server Error".getBytes(UTF_8));
            return;
        }
        String path = unquote(request.getRequestURI());
        String method = request.getMethod();
        // Step 1
        RouteMatcher.Route route = edge.router().match(method, path);
        if (route == null) {
            error(response, 404, "NOT_FOUND", "Not found.");
            return;
        }
        if (route == RouteMatcher.Route.HEALTHZ) {
            write(response, 200, "application/json", "{\"status\":\"ok\"}".getBytes(UTF_8));
            return;
        }
        // Step 2: a declared length over the limit is refused before any of the body is read.
        String declared = request.getHeader("content-length");
        if (declared != null && !declared.isEmpty() && declared.chars().allMatch(c -> c >= '0' && c <= '9')
                && new BigInteger(declared).compareTo(MAX_DECLARED) > 0) {
            tooLarge(response);
            return;
        }
        byte[] body = request.getInputStream().readNBytes(MAX_BODY_BYTES + 1);
        if (body.length > MAX_BODY_BYTES) {
            tooLarge(response);
            return;
        }
        // Step 3: a valid token goes on as it is; any other authorization is dropped (nobody signed in, not an error).
        String authorization = request.getHeader("authorization");
        String sub = authorization == null || authorization.isEmpty() ? null : edge.tokens().subject(TokenVerifier.bearer(authorization));
        // Step 4: counted only when allowed; a refused request is never forwarded.
        Decision decision = RateLimitStep.decide(edge.counters(), edge.policies(), sub, request);
        if (!decision.allowed()) {
            response.setHeader("retry-after", Long.toString(RateLimitStep.retryAfterSeconds(decision.retryAfterMs())));
            error(response, 429, "RATE_LIMITED", "Too many requests. Please wait a moment and try again.");
            return;
        }
        String query = request.getQueryString();
        forward(response, method, path + (query == null || query.isEmpty() ? "" : "?" + query), upstreamHeaders(request, sub), body);
    }

    /** Forwarded-for headers, cookies and the rest never reach the upstream; a non-ASCII value is dropped (review PR #2 finding 5). */
    static Map<String, String> upstreamHeaders(HttpServletRequest request, String sub) {
        Map<String, String> headers = new LinkedHashMap<>();
        for (String name : PASSED_ON) {
            String value = request.getHeader(name);
            if (value != null && isAscii(value)) {
                headers.put(name, value);
            }
        }
        if (sub != null) {
            headers.put("authorization", request.getHeader("authorization"));
        }
        String requestId = request.getHeader("x-request-id");
        headers.put("x-request-id", requestId != null && !requestId.isEmpty() && isAscii(requestId)
                ? requestId : UUID.randomUUID().toString().replace("-", ""));
        return headers;
    }

    /** Step 5. Not connected: mark that replica down and try one other (nothing was sent). Sent, then dropped: 502, never retried. */
    private void forward(HttpServletResponse response, String method, String target, Map<String, String> headers, byte[] body)
            throws IOException {
        String failed = null;
        for (int attempt = 0; attempt < 2; attempt++) {
            String upstream = edge.balancer().pick(failed);
            if (upstream == null) {
                break;
            }
            HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(upstream + quoteTarget(target)))
                    .timeout(edge.upstreamTimeout())
                    .method(method, HttpRequest.BodyPublishers.ofByteArray(body));
            builder.setHeader("accept", "*/*"); // httpx's default when the client sent none, so upstreams see what 2python sends
            headers.forEach(builder::setHeader);
            CompletableFuture<HttpResponse<byte[]>> call = edge.forwards().sendAsync(builder.build(), HttpResponse.BodyHandlers.ofByteArray());
            HttpResponse<byte[]> answer;
            try {
                answer = call.get(edge.upstreamTimeout().toMillis(), TimeUnit.MILLISECONDS);
            } catch (TimeoutException e) {
                call.cancel(true);
                timedOut(response);
                return;
            } catch (InterruptedException e) {
                call.cancel(true);
                Thread.currentThread().interrupt();
                throw new IOException("interrupted while waiting for the upstream", e);
            } catch (ExecutionException e) {
                Throwable cause = e.getCause();
                if (cause instanceof ConnectException || cause instanceof HttpConnectTimeoutException) { // nothing was sent: safe to retry
                    edge.balancer().markDown(upstream);
                    failed = upstream;
                    continue;
                } else if (cause instanceof HttpTimeoutException) {
                    timedOut(response);
                } else if (cause instanceof IOException) { // sent, then the upstream dropped: a mutation may have run, so no retry
                    error(response, 502, "UPSTREAM_ERROR", "The upstream closed the connection before answering.");
                } else {
                    throw new IOException("forward failed", cause);
                }
                return;
            }
            response.setHeader("x-upstream", upstream);
            String type = answer.headers().firstValue("content-type").orElse(null);
            write(response, answer.statusCode(), type, answer.body());
            return;
        }
        unavailable(response);
    }

    private static void tooLarge(HttpServletResponse response) throws IOException {
        error(response, 413, "PAYLOAD_TOO_LARGE", "The request body is larger than 100 KB.");
    }

    private static void unavailable(HttpServletResponse response) throws IOException {
        error(response, 503, "UPSTREAM_UNAVAILABLE", "No healthy upstream is available.");
    }

    private static void timedOut(HttpServletResponse response) throws IOException {
        error(response, 504, "UPSTREAM_TIMEOUT", "The upstream did not answer within 10 seconds.");
    }

    /** `{"errors":[{"message":...,"extensions":{"code":...}}]}` as Starlette's JSONResponse writes it (messages need no escaping). */
    static void error(HttpServletResponse response, int status, String code, String message) throws IOException {
        String json = "{\"errors\":[{\"message\":\"" + message + "\",\"extensions\":{\"code\":\"" + code + "\"}}]}";
        write(response, status, "application/json", json.getBytes(UTF_8));
    }

    /** Status, content type (left out when null), length and body; flushed, so the client has it before any unread body is swallowed. */
    private static void write(HttpServletResponse response, int status, String contentType, byte[] body) throws IOException {
        response.setStatus(status);
        if (contentType != null) {
            response.setContentType(contentType);
        }
        response.setContentLength(body.length);
        response.getOutputStream().write(body);
        response.flushBuffer();
    }

    private static boolean isAscii(String s) {
        return s.chars().allMatch(c -> c < 0x80);
    }

    /** Percent-decoding as uvicorn does for `scope["path"]` (urllib.parse.unquote: UTF-8, bad bytes replaced, bad escapes kept). */
    static String unquote(String raw) {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        for (int i = 0; i < raw.length(); i++) {
            char c = raw.charAt(i);
            if (c == '%' && i + 2 < raw.length() && hex(raw.charAt(i + 1)) >= 0 && hex(raw.charAt(i + 2)) >= 0) {
                out.write(hex(raw.charAt(i + 1)) * 16 + hex(raw.charAt(i + 2)));
                i += 2;
            } else {
                out.writeBytes(String.valueOf(c).getBytes(UTF_8));
            }
        }
        return out.toString(UTF_8);
    }

    /** The target as a valid URI: characters a URI may not hold are percent-encoded (UTF-8), as httpx does; valid escapes stay. */
    static String quoteTarget(String target) {
        StringBuilder out = new StringBuilder();
        for (int i = 0; i < target.length(); i++) {
            char c = target.charAt(i);
            boolean escape = c == '%' && i + 2 < target.length() && hex(target.charAt(i + 1)) >= 0 && hex(target.charAt(i + 2)) >= 0;
            if (escape || (c < 0x80 && (Character.isLetterOrDigit(c) || "-._~!$&'()*+,;=:@/?".indexOf(c) >= 0))) {
                out.append(c);
            } else {
                for (byte b : String.valueOf(c).getBytes(UTF_8)) {
                    out.append('%').append(String.format("%02X", b & 0xff));
                }
            }
        }
        return out.toString();
    }

    private static int hex(char c) {
        return Character.digit(c, 16) >= 0 && c < 0x80 ? Character.digit(c, 16) : -1;
    }
}
