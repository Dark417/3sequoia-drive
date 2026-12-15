package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;

import com.fasterxml.jackson.core.json.JsonReadFeature;
import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.json.JsonMapper;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.SecurityException;
import io.jsonwebtoken.security.VerifySecureDigestRequest;
import java.io.ByteArrayInputStream;
import java.io.InputStream;
import java.math.BigDecimal;
import java.math.BigInteger;
import java.security.Provider;
import java.security.SecureRandom;
import java.time.Instant;
import java.util.Arrays;
import java.util.Base64;
import javax.crypto.SecretKey;

/**
 * HS256 tokens as 2python accepts them (user's card P4-F4-T6, answer A): jjwt checks the signature ({@code Jwts.SIG.HS256} only);
 * this class keeps PyJWT 2.x's token shape and claim rules on the raw JSON, because jjwt's own parser answers differently on
 * odd tokens. PyJWT `jwt.decode(..., algorithms=["HS256"], require exp/sub/iat)` plus `sequoia_common.auth.verify_token`
 * (string canonical-id `sub`, integer `iat` at most 60 s ahead, at most 24 h of life, not expired).
 * Checked against the edge's token vectors from 2python. Two copies: `common` and api-gateway (a test checks they match).
 */
final class TokenCheck {
    private static final BigInteger LIFETIME_SECONDS = BigInteger.valueOf(86_400);
    private static final double IAT_LEEWAY_SECONDS = 60;
    private static final BigInteger MAX_ID = BigInteger.valueOf(Long.MAX_VALUE);
    private static final ObjectMapper JSON = JsonMapper.builder()
            .enable(JsonReadFeature.ALLOW_NON_NUMERIC_NUMBERS) // Python's json reads NaN and Infinity
            .enable(DeserializationFeature.FAIL_ON_TRAILING_TOKENS)
            .build();

    private TokenCheck() {}

    /** The subject of a valid token, else null; never throws for a bad token. */
    static String subject(String token, SecretKey key, Instant now) {
        JsonNode claims = claims(token, key, now);
        return claims == null ? null : claims.get("sub").textValue();
    }

    /** All claims of a valid token, else null. `role` (P5) is not checked here: the edge does not look at it, Tokens does. */
    static JsonNode claims(String token, SecretKey key, Instant now) {
        if (token == null || token.isEmpty()) {
            return null;
        }
        byte[] jwt = token.getBytes(UTF_8);
        int last = lastDot(jwt);
        int first = firstDot(jwt);
        if (last < 0 || first == last) { // "Not enough segments"
            return null;
        }
        JsonNode header = parse(segment(jwt, 0, first));
        if (header == null || !header.isObject()) {
            return null;
        }
        JsonNode b64 = header.get("b64");
        if (b64 != null && b64.isBoolean() && !b64.booleanValue()) { // detached payloads are never passed in
            return null;
        }
        byte[] payload = segment(jwt, first + 1, last);
        byte[] signature = segment(jwt, last + 1, jwt.length);
        if (payload == null || signature == null || !headersValid(header)) {
            return null;
        }
        JsonNode alg = header.get("alg");
        if (alg == null || !alg.isTextual() || !alg.textValue().equals("HS256")) {
            return null;
        }
        if (!signatureValid(Arrays.copyOf(jwt, last), signature, key)) {
            return null;
        }
        JsonNode claims = parse(payload);
        return claims != null && claims.isObject() && subjectOf(claims, seconds(now)) != null ? claims : null;
    }

    /** jjwt's HS256 check over the signing input (constant-time compare inside jjwt). */
    private static boolean signatureValid(byte[] signingInput, byte[] signature, SecretKey key) {
        try {
            return Jwts.SIG.HS256.verify(new Signed(signingInput, signature, key));
        } catch (SecurityException | IllegalArgumentException e) { // e.g. an empty signature
            return false;
        }
    }

    private record Signed(byte[] input, byte[] digest, SecretKey key) implements VerifySecureDigestRequest<SecretKey> {
        @Override
        public InputStream getPayload() {
            return new ByteArrayInputStream(input);
        }

        @Override
        public byte[] getDigest() {
            return digest;
        }

        @Override
        public SecretKey getKey() {
            return key;
        }

        @Override
        public Provider getProvider() {
            return null; // the JDK's
        }

        @Override
        public SecureRandom getSecureRandom() {
            return null; // not used to verify
        }
    }

    /** PyJWT's claim checks with verify_exp and verify_iat off, then verify_token's own. */
    private static String subjectOf(JsonNode claims, double now) {
        for (String required : new String[] {"exp", "sub", "iat"}) {
            if (claims.get(required) == null || claims.get(required).isNull()) {
                return null;
            }
        }
        JsonNode nbf = claims.get("nbf");
        if (nbf != null) {
            BigInteger notBefore = pythonInt(nbf);
            if (notBefore == null || new BigDecimal(notBefore).compareTo(new BigDecimal(now)) > 0) {
                return null;
            }
        }
        if (truthy(claims.get("aud"))) { // no audience is expected, so any audience is wrong
            return null;
        }
        JsonNode jti = claims.get("jti");
        JsonNode sub = claims.get("sub");
        JsonNode exp = claims.get("exp");
        JsonNode iat = claims.get("iat");
        if ((jti != null && !jti.isTextual()) || !sub.isTextual() || sub.textValue().isEmpty()) {
            return null;
        }
        if (!(exp.isNumber() || exp.isBoolean()) || !iat.isIntegralNumber()) {
            return null;
        }
        BigInteger issued = iat.bigIntegerValue();
        if (exp.isFloatingPointNumber()) {
            double expires = exp.doubleValue();
            if (expires - issued.doubleValue() > LIFETIME_SECONDS.doubleValue() || now >= expires) {
                return null;
            }
        } else {
            BigInteger expires = exp.isBoolean() ? (exp.booleanValue() ? BigInteger.ONE : BigInteger.ZERO) : exp.bigIntegerValue();
            if (expires.subtract(issued).compareTo(LIFETIME_SECONDS) > 0 || new BigDecimal(now).compareTo(new BigDecimal(expires)) >= 0) {
                return null;
            }
        }
        if (new BigDecimal(issued).compareTo(new BigDecimal(now + IAT_LEEWAY_SECONDS)) > 0) {
            return null;
        }
        return canonicalId(sub.textValue()) ? sub.textValue() : null;
    }

    /** `kid` must be a string; `crit` may only name `b64`, which must be present (PyJWT _validate_headers). */
    private static boolean headersValid(JsonNode header) {
        JsonNode kid = header.get("kid");
        if (kid != null && !kid.isTextual()) {
            return false;
        }
        JsonNode crit = header.get("crit");
        if (crit == null) {
            return true;
        }
        if (!crit.isArray() || crit.isEmpty()) {
            return false;
        }
        for (JsonNode ext : crit) {
            if (!ext.isTextual() || !ext.textValue().equals("b64") || !header.has("b64")) {
                return false;
            }
        }
        return true;
    }

    /** One base64url segment as PyJWT 2.x reads it: at most `==` padding, only when the length is a multiple of 4, canonical. */
    private static byte[] segment(byte[] jwt, int from, int to) {
        int end = to;
        while (end > from && jwt[end - 1] == '=') {
            end--;
        }
        int padding = to - end;
        int length = end - from;
        if (padding > 2 || (padding > 0 && (to - from) % 4 != 0) || length % 4 == 1) {
            return null;
        }
        for (int i = from; i < end; i++) {
            byte c = jwt[i];
            if (!((c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '-' || c == '_')) {
                return null;
            }
        }
        byte[] stripped = Arrays.copyOfRange(jwt, from, end);
        byte[] decoded = Base64.getUrlDecoder().decode(stripped);
        return Arrays.equals(Base64.getUrlEncoder().withoutPadding().encode(decoded), stripped) ? decoded : null;
    }

    private static JsonNode parse(byte[] json) {
        if (json == null) {
            return null;
        }
        try {
            return JSON.readTree(json);
        } catch (java.io.IOException e) {
            return null;
        }
    }

    /** Python's `int(value)` for a JSON value, or null where Python raises. Strings: ASCII digits, `_` between digits. */
    private static BigInteger pythonInt(JsonNode value) {
        if (value.isBoolean()) {
            return value.booleanValue() ? BigInteger.ONE : BigInteger.ZERO;
        }
        if (value.isIntegralNumber()) {
            return value.bigIntegerValue();
        }
        if (value.isFloatingPointNumber()) {
            double d = value.doubleValue();
            return Double.isFinite(d) ? new BigDecimal(d).toBigInteger() : null;
        }
        if (!value.isTextual()) {
            return null;
        }
        String s = value.textValue().strip();
        boolean negative = s.startsWith("-");
        if (negative || s.startsWith("+")) {
            s = s.substring(1);
        }
        if (!s.matches("[0-9]+(_[0-9]+)*")) {
            return null;
        }
        BigInteger n = new BigInteger(s.replace("_", ""));
        return negative ? n.negate() : n;
    }

    /** Python truthiness of a JSON value; null when absent. */
    private static boolean truthy(JsonNode value) {
        if (value == null || value.isNull()) {
            return false;
        }
        if (value.isBoolean()) {
            return value.booleanValue();
        }
        if (value.isIntegralNumber()) {
            return value.bigIntegerValue().signum() != 0;
        }
        if (value.isNumber()) {
            return value.doubleValue() != 0; // NaN is truthy in Python too
        }
        if (value.isTextual()) {
            return !value.textValue().isEmpty();
        }
        return !value.isEmpty();
    }

    /** sequoia_common.ids.parse_id: `0` or ASCII digits without a leading zero, at most 2^63 - 1. */
    private static boolean canonicalId(String s) {
        return s.length() <= 19 && s.matches("0|[1-9][0-9]*") && new BigInteger(s).compareTo(MAX_ID) <= 0;
    }

    /** Seconds since the epoch at microsecond precision, rounded as Python's `datetime.timestamp()`. */
    private static double seconds(Instant t) {
        return (t.getEpochSecond() * 1_000_000L + t.getNano() / 1_000) / 1e6;
    }

    private static int lastDot(byte[] b) {
        for (int i = b.length - 1; i >= 0; i--) {
            if (b[i] == '.') {
                return i;
            }
        }
        return -1;
    }

    private static int firstDot(byte[] b) {
        for (int i = 0; i < b.length; i++) {
            if (b[i] == '.') {
                return i;
            }
        }
        return -1;
    }
}
