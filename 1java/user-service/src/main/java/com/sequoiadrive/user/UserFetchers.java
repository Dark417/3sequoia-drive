package com.sequoiadrive.user;

import com.sequoiadrive.common.Tokens;
import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsDataFetchingEnvironment;
import com.netflix.graphql.dgs.context.DgsContext;
import com.netflix.graphql.dgs.DgsEntityFetcher;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.InputArgument;
import com.sequoiadrive.common.Bearer;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Ids;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Clock;
import java.util.HexFormat;
import java.util.Map;
import org.sqlite.SQLiteErrorCode;
import org.sqlite.SQLiteException;

/** The user subgraph of contracts/graphql/user.graphqls; the same rules as 2python's user_service/schema.py. */
@DgsComponent
public class UserFetchers {
    static final int MIN_PASSWORD = 8;
    static final int MAX_PASSWORD = 128;
    /** Verified against when the email is unknown, so both login failures cost about the same. */
    private static final String FAKE_HASH = PasswordHashing.hash("not-a-real-password");

    private final Users users;
    private final Tokens tokens;
    private final LoginCounter logins;
    private final Clock clock;

    UserFetchers(Users users, Tokens tokens, LoginCounter logins, Clock clock) {
        this.users = users;
        this.tokens = tokens;
        this.logins = logins;
        this.clock = clock;
    }

    /** User's GraphQL shape: the id is served as a canonical decimal string. */
    public record User(String id, String email) {
        static User of(UserRow row) {
            return new User(Long.toString(row.getId()), row.getEmail());
        }
    }

    public record AuthPayload(String token, User user) {}

    private AuthPayload payload(UserRow row) {
        return new AuthPayload(tokens.issue(Long.toString(row.getId()), clock.instant()), User.of(row));
    }

    private static BusinessException invalidCredentials() {
        return new BusinessException("INVALID_CREDENTIALS", "Email or password is incorrect.");
    }

    @DgsQuery
    public User me(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String authorization = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        String sub = tokens.verify(Bearer.token(authorization), clock.instant());
        return sub == null ? null : find(sub);
    }

    @DgsMutation
    public AuthPayload register(@InputArgument("email") String email, @InputArgument("password") String password) {
        String normal = Emails.normalize(email);
        if (normal == null) {
            throw new BusinessException("INVALID_EMAIL", "Enter a valid email address.");
        }
        int length = password.codePointCount(0, password.length());
        if (length < MIN_PASSWORD || length > MAX_PASSWORD) {
            throw new BusinessException("WEAK_PASSWORD", "Password must be 8 to 128 characters.");
        }
        UserRow row = new UserRow(normal, PasswordHashing.hash(password), clock.instant());
        try {
            row = users.saveAndFlush(row);
        } catch (RuntimeException e) { // the unique constraint decides concurrent registrations
            if (!isUniqueViolation(e)) {
                throw e;
            }
            throw new BusinessException("EMAIL_TAKEN", "This email is already registered.");
        }
        return payload(row);
    }

    @DgsMutation
    public AuthPayload login(@InputArgument("email") String email, @InputArgument("password") String password) {
        String normal = Emails.normalize(email);
        if (normal == null) { // no account can have this email: no hashing, nothing to learn
            throw invalidCredentials();
        }
        // Every attempt counts, right or wrong; a refused one is not recorded. A hash keeps the key short.
        if (!logins.allow(loginKey(normal))) {
            throw new BusinessException("RATE_LIMITED", "Too many login attempts. Try again later.");
        }
        UserRow row = users.findByEmail(normal).orElse(null);
        boolean ok = PasswordHashing.verify(row != null ? row.getPasswordHash() : FAKE_HASH, password);
        if (row == null || !ok) {
            throw invalidCredentials();
        }
        return payload(row);
    }

    @DgsEntityFetcher(name = "User")
    public User userEntity(Map<String, Object> representation) {
        // As 2python's str(id): a JSON integer is read as its decimal text, then the same canonical check (review PR #2 round 3)
        Object id = representation.get("id");
        if (id instanceof Integer || id instanceof Long || id instanceof java.math.BigInteger) {
            id = id.toString();
        }
        return id instanceof String s ? find(s) : null;
    }

    private User find(String id) {
        java.util.OptionalLong parsed = Ids.parse(id);
        return parsed.isEmpty() ? null : users.findById(parsed.getAsLong()).map(User::of).orElse(null);
    }

    /** Hibernate's SQLite dialect does not translate a unique violation, so look for SQLite's own result code. */
    private static boolean isUniqueViolation(Throwable e) {
        for (; e != null; e = e.getCause()) {
            if (e instanceof SQLiteException s && s.getResultCode() == SQLiteErrorCode.SQLITE_CONSTRAINT_UNIQUE) {
                return true;
            }
        }
        return false;
    }

    /** A hash keeps the key at 70 characters, so the longest valid email fits local-cache's 256 (Codex Review P3 finding 1). */
    static String loginKey(String normalEmail) {
        return "login:" + sha256(normalEmail);
    }

    private static String sha256(String text) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(text.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 is part of every JDK", e);
        }
    }
}
