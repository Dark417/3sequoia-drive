package com.sequoiadrive.common;

import static java.nio.charset.StandardCharsets.UTF_8;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import java.math.BigInteger;
import java.time.Instant;
import java.util.Date;
import javax.crypto.SecretKey;

/**
 * HS256 tokens as 2python's sequoia_common.auth issues them: claims sub (canonical id string), iat, exp = iat + 24 h;
 * no aud or iss. Verify rejects any other algorithm (alg=none included), a bad signature, expiry, a non-string or non-canonical sub,
 * a non-integer iat, a life over 24 h and an iat more than 60 s ahead. The clock is passed in.
 * Known gap (P4 eval, 2026-12-14): jjwt normalises claims and parses the token its own way, so on odd tokens signed with
 * the secret (string or float iat/exp, non-canonical base64, duplicate keys, aud) it answers differently from PyJWT on
 * 27 of the edge's 136 token vectors. Decision card with P4-F4-T6.
 */
public final class Tokens {
    static final int MIN_SECRET_LENGTH = 32;
    static final long LIFETIME_SECONDS = 86_400;
    private static final long IAT_LEEWAY_SECONDS = 60;
    private static final BigInteger MAX_ID = BigInteger.valueOf(Long.MAX_VALUE);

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

    /** The user id, or null for any token 2python's verify_token refuses. */
    public String verify(String token, Instant now) {
        if (token == null || token.isEmpty()) {
            return null;
        }
        Claims claims;
        try {
            claims = Jwts.parser()
                    .verifyWith(key)
                    .sig().clear().add(Jwts.SIG.HS256).and()  // HS256 only: jjwt would also take HS384/HS512 with a long key
                    .clock(() -> Date.from(now))
                    .build()
                    .parseSignedClaims(token)
                    .getPayload();
        } catch (JwtException | IllegalArgumentException e) {
            return null;
        }
        Object sub = claims.get("sub");
        Object iat = claims.get("iat");
        Object exp = claims.get("exp");
        if (!(sub instanceof String s) || s.isEmpty() || !(exp instanceof Number e) || !(iat instanceof Integer || iat instanceof Long)) {
            return null;
        }
        double nowSeconds = now.toEpochMilli() / 1000.0;
        long issued = ((Number) iat).longValue();
        if (e.doubleValue() - issued > LIFETIME_SECONDS || issued > nowSeconds + IAT_LEEWAY_SECONDS || nowSeconds >= e.doubleValue()) {
            return null;
        }
        return canonicalId(s) ? s : null;
    }

    /** sequoia_common.ids.parse_id: `0` or ASCII digits without a leading zero, at most 2^63 - 1. */
    private static boolean canonicalId(String s) {
        return s.length() <= 19 && s.matches("0|[1-9][0-9]*") && new BigInteger(s).compareTo(MAX_ID) <= 0;
    }
}
