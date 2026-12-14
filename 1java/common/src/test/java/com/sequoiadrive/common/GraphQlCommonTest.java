package com.sequoiadrive.common;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;

/** The shared GraphQL behaviour through real HTTP, on the test subgraph TestApp (schema/test.graphqls). */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class GraphQlCommonTest {
    static final String JSON = "application/json";
    static final String TEXT = "text/plain;charset=utf-8";

    @LocalServerPort
    int port;

    HttpResponse<String> send(String method, String contentType, String body, String accept) throws Exception {
        HttpRequest.Builder b = HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/graphql"));
        if (contentType != null) {
            b.header("Content-Type", contentType);
        }
        if (accept != null) {
            b.header("Accept", accept);
        }
        b.method(method, body == null ? HttpRequest.BodyPublishers.noBody() : HttpRequest.BodyPublishers.ofString(body));
        return HttpClient.newHttpClient().send(b.build(), HttpResponse.BodyHandlers.ofString());
    }

    String post(String body) throws Exception {
        HttpResponse<String> r = send("POST", JSON, body, null);
        assertEquals(200, r.statusCode(), r.body());
        return r.body();
    }

    @Test
    void businessErrorCarriesOnlyTheCode() throws Exception {
        assertEquals("{\"errors\":[{\"message\":\"failed with VEHICLE_NOT_FOUND\",\"locations\":[{\"line\":1,\"column\":2}],"
                + "\"path\":[\"fail\"],\"extensions\":{\"code\":\"VEHICLE_NOT_FOUND\"}}],\"data\":{\"fail\":null}}",
                post("{\"query\":\"{fail(code:\\\"VEHICLE_NOT_FOUND\\\")}\"}"));
    }

    @Test
    void dateTimeIsParsedAndPrintedLikePython() throws Exception {
        assertEquals("{\"data\":{\"echo\":\"2040-05-01T04:30:00Z\"}}",
                post("{\"query\":\"query($p:DateTime){echo(at:$p)}\",\"variables\":{\"p\":\"2040-05-01T10:00:00.5+05:30\"}}"));
    }

    @ParameterizedTest
    @CsvSource(delimiter = '|', value = {
        "{\"query\":\"query($p:DateTime){echo(at:$p)}\",\"variables\":{\"p\":\"garbage\"}}",
        "{\"query\":\"query($p:DateTime){echo(at:$p)}\",\"variables\":{\"p\":\"2040-05-01T10:00:00+18:01\"}}",
        "{\"query\":\"query($p:DateTime){echo(at:$p)}\",\"variables\":{\"p\":5}}",
        "{\"query\":\"{echo(at:\\\"2040-05-01T10:00:00\\\")}\"}",
        "{\"query\":\"{echo(at:5)}\"}",
    })
    void badDateTimeIsInvalidDates(String body) throws Exception {
        String r = post(body);
        assertTrue(r.contains("\"code\":\"INVALID_DATES\""), r);
        assertTrue(r.contains(DateTimes.INVALID_MESSAGE), r);
        assertTrue(!r.contains("\"data\":{"), r);
    }

    /** P4-F5-T1 parity: a bad DateTime variable reads as in 2python, and carries only the code (no classification). */
    @Test
    void badDateTimeVariableIsWordedLikePython() throws Exception {
        String r = post("{\"query\":\"query($p:DateTime){echo(at:$p)}\",\"variables\":{\"p\":\"2040-05-01T10:00:00\"}}");
        assertTrue(r.contains("\"message\":\"Variable '$p' has invalid value: " + DateTimes.INVALID_MESSAGE + "\""), r);
        assertTrue(r.contains("\"extensions\":{\"code\":\"INVALID_DATES\"}"), r);
        assertTrue(!r.contains("classification"), r);
    }

    @Test
    void dateTimeDescriptionComesFromTheSchemaFile() throws Exception {
        assertEquals("{\"data\":{\"__type\":{\"description\":\"Test description.\"}}}",
                post("{\"query\":\"{__type(name:\\\"DateTime\\\"){description}}\"}"));
    }

    @Test
    void unknownEntityIsNullNotAnError() throws Exception {
        assertEquals("{\"data\":{\"_entities\":[null]}}", post("{\"query\":\"query($r:[_Any!]!){_entities(representations:$r){__typename}}\","
                + "\"variables\":{\"r\":[{\"__typename\":\"Thing\",\"id\":\"999\"}]}}"));
    }

    /** Status, content type and body as the 2python subgraphs answer them (measured 2026-12-14). */
    @ParameterizedTest
    @CsvSource(delimiter = '|', nullValues = "~", value = {
        "POST  |application/json          |{not json                                |~        |400|text|Unable to parse request body as JSON",
        "POST  |application/json          |                                         |~        |400|text|Unable to parse request body as JSON",
        "POST  |application/json          |{\"query\":\"{echo}\"} x                 |~        |400|text|Unable to parse request body as JSON",
        "POST  |application/json          |[]                                       |~        |400|text|Batching is not enabled",
        "POST  |application/json          |{}                                       |~        |400|text|No GraphQL query found in the request",
        "POST  |application/json          |{\"query\":\"\"}                         |~        |400|text|No GraphQL query found in the request",
        "POST  |application/json          |{\"query\":null}                         |~        |400|text|No GraphQL query found in the request",
        "POST  |application/json          |{\"query\":5}                            |~        |400|text|The GraphQL operation's `query` must be a string or null, if provided.",
        "POST  |application/json          |{\"query\":\"{echo}\",\"variables\":\"x\"} |~      |400|text|The GraphQL operation's `variables` must be an object or null, if provided.",
        "POST  |application/json          |{\"query\":\"{echo}\",\"extensions\":[]} |~        |400|text|The GraphQL operation's `extensions` must be an object or null, if provided.",
        "POST  |text/plain                |{\"query\":\"{echo}\"}                   |~        |400|text|Unsupported content type",
        "POST  |~                         |{\"query\":\"{echo}\"}                   |~        |400|text|Unsupported content type",
        "POST  |application/json; charset=utf-8|{\"query\":\"{echo}\"}              |~        |200|json|{\"data\":{\"echo\":null}}",
        "GET   |~                         |~                                        |*/*      |404|text|Not Found",
        "GET   |~                         |~                                        |text/html|404|text|Not Found",
        "GET   |~                         |~                                        |application/json|400|text|No GraphQL query found in the request",
        "PUT   |application/json          |{\"query\":\"{echo}\"}                   |~        |405|json|{\"detail\":\"Method Not Allowed\"}",
        "DELETE|~                         |~                                        |~        |405|json|{\"detail\":\"Method Not Allowed\"}",
        "PATCH |application/json          |{}                                       |~        |405|json|{\"detail\":\"Method Not Allowed\"}",
    })
    void badRequestsAnswerLikePython(String method, String contentType, String body, String accept, int status, String kind,
            String expected) throws Exception {
        HttpResponse<String> r = send(method, contentType, body == null ? (method.equals("POST") ? "" : null) : body, accept);
        assertEquals(status, r.statusCode(), r.body());
        assertEquals(kind.equals("text") ? TEXT : JSON, r.headers().firstValue("Content-Type").orElse(""));
        assertEquals(expected, r.body());
        if (status == 405) {
            assertEquals("GET", r.headers().firstValue("Allow").orElse(""));
        }
    }
}
