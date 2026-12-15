package com.sequoiadrive.common;

import static java.nio.charset.StandardCharsets.UTF_8;

import com.fasterxml.jackson.databind.JsonNode;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.time.Instant;
import java.util.Date;
import java.util.Set;
import javax.crypto.SecretKey;

/**
 * HS256 tokens as 2python's sequoia_common.auth issues them: claims sub (canonical id string), iat, exp = iat + 24 h, role;
 * no aud or iss. Verify rejects any other algorithm (alg=none included), a bad signature, expiry, a non-string or non-canonical sub,
 * a non-integer iat, a life over 24 h and an iat more than 60 s ahead. The clock is passed in.
 * Verifying: jjwt checks the HS256 signature, {@link TokenCheck} keeps PyJWT's token shape and claim rules (card P4-F4-T6, A),
 * so it answers like PyJWT on every one of the edge's token vectors.
 */
public final class Tokens {
    static final int MIN_SECRET_LENGTH = 32;
    static final long LIFETIME_SECONDS = 86_400;
    private static final Set<String> ROLES = Set.of("CUSTOMER", "STAFF", "ADMIN");

    /** Who a valid token is from. Services trust the role as it is in the token (card D2, P5). */
    public record Identity(String sub, String role) {
        public boolean isStaff() {
            return role.equals("STAFF") || role.equals("ADMIN");
        }

        public boolean isAdmin() {
            return role.equals("ADMIN");
        }
    }

    private final SecretKey key;

    public Tokens(String secret) {
        if (secret == null || secret.length() < MIN_SECRET_LENGTH) {
            throw new IllegalArgumentException("JWT_SECRET must be set to a string of at least " + MIN_SECRET_LENGTH + " characters");
        }
        this.key = Keys.hmacShaKeyFor(secret.getBytes(UTF_8));
    }

    public String issue(String userId, Instant now) {
        return issue(userId, "CUSTOMER", now);
    }

    public String issue(String userId, String role, Instant now) {
        long iat = now.getEpochSecond();
        return Jwts.builder()
                .subject(userId)
                .issuedAt(new Date(iat * 1000))
                .expiration(new Date((iat + LIFETIME_SECONDS) * 1000))
                .claim("role", role)
                .signWith(key, Jwts.SIG.HS256)
                .compact();
    }

    /** The user id, or null for any token 2python's verify_token refuses (jjwt signature check + {@link TokenCheck}). */
    public String verify(String token, Instant now) {
        return TokenCheck.subject(token, key, now);
    }

    /** {@link #verify} plus the role, or null: no role claim (a token from before P5) is CUSTOMER, an unknown one is nobody. */
    public Identity identity(String token, Instant now) {
        JsonNode claims = TokenCheck.claims(token, key, now);
        if (claims == null) {
            return null;
        }
        JsonNode role = claims.get("role");
        if (role == null) {
            return new Identity(claims.get("sub").textValue(), "CUSTOMER");
        }
        return role.isTextual() && ROLES.contains(role.textValue()) ? new Identity(claims.get("sub").textValue(), role.textValue()) : null;
    }
}
