package com.sequoiadrive.localcache;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import jakarta.servlet.http.HttpServletRequest;
import java.io.IOException;
import java.util.Locale;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestMethod;
import org.springframework.web.bind.annotation.RestController;

/**
 * Internal east-west HTTP + JSON, byte for byte what 2python's `local_cache` (FastAPI) answers, so either stack's gateway and
 * user-service can talk to either `local-cache`: `GET /healthz`, `POST /v1/record`, FastAPI's 404, 405, 307 (trailing slash) and 422.
 * One catch-all mapping, so the error shapes are ours and not Spring's.
 */
@RestController
class LocalCacheController {
    private static final ObjectMapper JSON = new ObjectMapper().enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS);

    private final CounterStore store;

    LocalCacheController(CounterStore store) {
        this.store = store;
    }

    // OPTIONS is listed because Spring leaves it out of a mapping without methods and answers it itself.
    @RequestMapping(value = "/**", method = {RequestMethod.GET, RequestMethod.HEAD, RequestMethod.POST, RequestMethod.PUT,
            RequestMethod.DELETE, RequestMethod.PATCH, RequestMethod.OPTIONS})
    ResponseEntity<String> handle(HttpServletRequest request) throws IOException {
        String path = request.getRequestURI();
        String allow = allowed(path);
        if (allow == null) {
            if (path.length() > 1 && path.endsWith("/") && allowed(path.substring(0, path.length() - 1)) != null) {
                String url = request.getRequestURL().toString();
                String query = request.getQueryString();
                return ResponseEntity.status(HttpStatus.TEMPORARY_REDIRECT)
                        .header(HttpHeaders.LOCATION, url.substring(0, url.length() - 1) + (query == null ? "" : "?" + query))
                        .build();
            }
            return json(HttpStatus.NOT_FOUND, "{\"detail\":\"Not Found\"}");
        }
        if (!allow.equals(request.getMethod())) {
            return ResponseEntity.status(HttpStatus.METHOD_NOT_ALLOWED).header(HttpHeaders.ALLOW, allow)
                    .contentType(MediaType.APPLICATION_JSON).body("{\"detail\":\"Method Not Allowed\"}");
        }
        if (path.equals("/healthz")) {
            return json(HttpStatus.OK, "{\"status\":\"ok\"}");
        }
        return record(request);
    }

    private static String allowed(String path) {
        return switch (path) {
            case "/healthz" -> "GET";
            case "/v1/record" -> "POST";
            default -> null;
        };
    }

    private ResponseEntity<String> record(HttpServletRequest request) throws IOException {
        byte[] bytes = request.getInputStream().readAllBytes();
        ArrayNode errors = JsonNodeFactory.instance.arrayNode();
        if (bytes.length == 0) {
            errors.add(RecordRequest.error("missing", "Field required", "body"));
        } else if (!isJson(request.getContentType())) {
            errors.add(RecordRequest.notObject("body")); // FastAPI hands a non-JSON body over as a string
        } else {
            try {
                JsonNode body = JSON.readTree(bytes);
                if (body.isMissingNode()) { // only white space
                    throw new JsonProcessingException("no content") {};
                }
                RecordRequest.Result result = RecordRequest.validate(body);
                if (result.request() != null) {
                    Decision d = store.recordAndAllow(result.request().key(), result.request().rules());
                    return json(HttpStatus.OK, "{\"allowed\":" + d.allowed() + ",\"retry_after_ms\":" + d.retryAfterMs() + "}");
                }
                errors = result.errors();
            } catch (JsonProcessingException e) {
                long at = e.getLocation() == null ? 0 : e.getLocation().getCharOffset();
                errors.add(RecordRequest.error("json_invalid", "JSON decode error", "body", (int) Math.max(at, 0)));
            }
        }
        return json(HttpStatus.UNPROCESSABLE_ENTITY, JSON.createObjectNode().set("detail", errors).toString());
    }

    private static boolean isJson(String contentType) {
        if (contentType == null) {
            return false;
        }
        String type = contentType.split(";", 2)[0].strip().toLowerCase(Locale.ROOT);
        return type.equals("application/json") || (type.startsWith("application/") && type.endsWith("+json"));
    }

    private static ResponseEntity<String> json(HttpStatus status, String body) {
        return ResponseEntity.status(status).contentType(MediaType.APPLICATION_JSON).body(body);
    }
}
