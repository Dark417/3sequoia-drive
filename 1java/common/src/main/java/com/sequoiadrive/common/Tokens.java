package com.sequoiadrive.common;

import static java.nio.charset.StandardCharsets.UTF_8;

import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.time.Instant;
import java.util.Date;
import javax.crypto.SecretKey;

/**
 * HS256 tokens as 2python's sequoia_common.auth issues them: claims sub (canonical id string), iat, exp = iat + 24 h;
 * no aud or iss. Verify rejects any other algorithm (alg=none included), a bad signature, expiry, a non-string or non-canonical sub,
 * a non-integer iat, a life over 24 h and an iat more than 60 s ahead. The clock is passed in.
 * Verifying: jjwt checks the HS256 signature, {@link TokenCheck} keeps PyJWT's token shape and claim rules (card P4-F4-T6, A),
 * so it answers like PyJWT on every one of the edge's token vectors.
 */
public final class Tokens {
    static final int MIN_SECRET_LENGTH = 32;
    static final long LIFETIME_SECONDS = 86_400;

    private final SecretKey key;

    public Tokens(String secret) {
        if (secret == null || secret.length() < MIN_SECRET_LENGTH) {
            throw new IllegalArgumentException("JWT_SECRET must be set to a string of at least " + MIN_SECRET_LENGTH + " characters");
        }
        this.key = Keys.hmacShaKeyFor(secret.getBytes(UTF_8));
    }

    public String issue(String userId, Instant now) {
        long iat = now.getEpochSecond();
        return Jwts.builder()
                .subject(userId)
                .issuedAt(new Date(iat * 1000))
                .expiration(new Date((iat + LIFETIME_SECONDS) * 1000))
                .signWith(key, Jwts.SIG.HS256)
                .compact();
    }

    /** The user id, or null for any token 2python's verify_token refuses (jjwt signature check + {@link TokenCheck}). */
    public String verify(String token, Instant now) {
        return TokenCheck.subject(token, key, now);
    }
}
