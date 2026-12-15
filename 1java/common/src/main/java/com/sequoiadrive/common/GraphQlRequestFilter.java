package com.sequoiadrive.common;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ReadListener;
import jakarta.servlet.ServletException;
import jakarta.servlet.ServletInputStream;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletRequestWrapper;
import jakarta.servlet.http.HttpServletResponse;
import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * Answers the requests to {@code /graphql} that never reach GraphQL, with the same status and body as the
 * {@code 2python} subgraphs (Strawberry on FastAPI), measured on 2026-12-14:
 * <ul>
 *   <li>a method other than GET and POST: 405, {@code {"detail":"Method Not Allowed"}}, {@code Allow: GET};</li>
 *   <li>GET without {@code query} from a browser-like client: 404 {@code Not Found} (no GraphQL IDE);</li>
 *   <li>POST without a JSON content type, with a body that is not JSON, a batch, no query or an empty one,
 *       or a {@code query}/{@code variables}/{@code extensions} of the wrong type: 400 with Strawberry's text.</li>
 * </ul>
 * Error bodies other than the 405 are {@code text/plain; charset=utf-8}. Valid requests pass through unchanged.
 */
public class GraphQlRequestFilter extends OncePerRequestFilter {
    static final String NO_QUERY = "No GraphQL query found in the request";

    private final ObjectMapper json = new ObjectMapper().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
            throws ServletException, IOException {
        String method = request.getMethod();
        if (!method.equals("GET") && !method.equals("POST")) {
            response.setStatus(405);
            response.setHeader("Allow", "GET");
            response.setContentType("application/json");
            response.getOutputStream().write("{\"detail\":\"Method Not Allowed\"}".getBytes(StandardCharsets.UTF_8));
            return;
        }
        if (method.equals("GET")) {
            String query = request.getParameter("query");
            if (query == null) {
                String accept = request.getHeader("Accept") == null ? "" : request.getHeader("Accept");
                boolean ide = accept.contains("text/html") || accept.contains("*/*");
                text(response, ide ? 404 : 400, ide ? "Not Found" : NO_QUERY);
            } else if (query.isEmpty()) {
                text(response, 400, NO_QUERY);
            } else {
                chain.doFilter(request, response);
            }
            return;
        }
        String contentType = request.getContentType() == null ? "" : request.getContentType().split(";", 2)[0];
        if (!contentType.contains("application/json")) {
            text(response, 400, "Unsupported content type");
            return;
        }
        byte[] body = request.getInputStream().readAllBytes();
        String problem = problem(body);
        if (problem != null) {
            text(response, 400, problem);
            return;
        }
        chain.doFilter(new ReplayedBody(request, body), response);
    }

    /** Strawberry's 400 text for this body, or null when it is a valid single operation. */
    private String problem(byte[] body) {
        JsonNode root;
        try {
            root = json.readTree(body);
        } catch (IOException e) {
            return "Unable to parse request body as JSON";
        }
        if (root == null || root.isMissingNode()) {
            return "Unable to parse request body as JSON";
        }
        if (root.isArray()) {
            return "Batching is not enabled";
        }
        if (!root.isObject()) {
            return NO_QUERY; // Python answers 500 here (it calls .get on a non-dict); 400 is the closest sane answer.
        }
        JsonNode query = root.path("query");
        if (!query.isMissingNode() && !query.isNull() && !query.isTextual()) {
            return "The GraphQL operation's `query` must be a string or null, if provided.";
        }
        if (!isObjectOrAbsent(root.path("variables"))) {
            return "The GraphQL operation's `variables` must be an object or null, if provided.";
        }
        if (!isObjectOrAbsent(root.path("extensions"))) {
            return "The GraphQL operation's `extensions` must be an object or null, if provided.";
        }
        if (!query.isTextual() || query.asText().isEmpty()) {
            return NO_QUERY;
        }
        return null;
    }

    private static boolean isObjectOrAbsent(JsonNode node) {
        return node.isMissingNode() || node.isNull() || node.isObject();
    }

    private static void text(HttpServletResponse response, int status, String message) throws IOException {
        response.setStatus(status);
        response.setContentType("text/plain; charset=utf-8");
        response.getOutputStream().write(message.getBytes(StandardCharsets.UTF_8));
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !"/graphql".equals(request.getRequestURI());
    }

    /** The request with its body read once by the filter and served again to DGS. */
    private static final class ReplayedBody extends HttpServletRequestWrapper {
        private final byte[] body;

        ReplayedBody(HttpServletRequest request, byte[] body) {
            super(request);
            this.body = body;
        }

        @Override
        public ServletInputStream getInputStream() {
            ByteArrayInputStream in = new ByteArrayInputStream(body);
            return new ServletInputStream() {
                @Override
                public int read() {
                    return in.read();
                }

                @Override
                public int read(byte[] b, int off, int len) {
                    return in.read(b, off, len);
                }

                @Override
                public boolean isFinished() {
                    return in.available() == 0;
                }

                @Override
                public boolean isReady() {
                    return true;
                }

                @Override
                public void setReadListener(ReadListener listener) {
                    throw new UnsupportedOperationException();
                }
            };
        }

        @Override
        public BufferedReader getReader() {
            return new BufferedReader(new InputStreamReader(getInputStream(), StandardCharsets.UTF_8));
        }

        @Override
        public int getContentLength() {
            return body.length;
        }

        @Override
        public long getContentLengthLong() {
            return body.length;
        }
    }
}
