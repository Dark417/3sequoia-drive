package com.sequoiadrive.gateway;

import static java.nio.charset.StandardCharsets.UTF_8;

import io.jsonwebtoken.security.Keys;
import java.time.Clock;
import javax.crypto.SecretKey;

/**
 * HS256 tokens as 2python accepts them: jjwt checks the signature, {@link TokenCheck} keeps PyJWT's token shape and claim
 * rules (user's card P4-F4-T6, answer A). Checked against vectors from 2python. The clock is passed in.
 */
final class HmacTokenVerifier implements TokenVerifier {
    static final int MIN_SECRET_LENGTH = 32;

    private final SecretKey key;
    private final Clock clock;

    HmacTokenVerifier(String secret, Clock clock) {
        this.key = Keys.hmacShaKeyFor(secret.getBytes(UTF_8));
        this.clock = clock;
    }

    @Override
    public String subject(String token) {
        return TokenCheck.subject(token, key, clock.instant());
    }
}
