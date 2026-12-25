package com.sequoiadrive.user;

import com.sequoiadrive.common.Emails;
import com.sequoiadrive.common.Texts;
import com.sequoiadrive.common.Tokens;
import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsData;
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
import org.springframework.transaction.support.TransactionTemplate;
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
    private final TransactionTemplate tx;

    UserFetchers(Users users, Tokens tokens, LoginCounter logins, Clock clock, TransactionTemplate tx) {
        this.users = users;
        this.tokens = tokens;
        this.logins = logins;
        this.clock = clock;
        this.tx = tx;
    }

    /** User's GraphQL shape: the id is served as a canonical decimal string. */
    public record User(String id, String email, String role, Profile profile, String displayName) {
        /** The profile is there for its owner and for STAFF and ADMIN only, once it was saved. */
        static User of(UserRow row, Tokens.Identity viewer) {
            String id = Long.toString(row.getId());
            boolean ownOrStaff = viewer != null && (viewer.isStaff() || viewer.sub().equals(id));
            boolean shown = ownOrStaff && row.getFullName() != null;
            // P9: the email is null here when this viewer may not see it; asking for it is FORBIDDEN then (userEmail)
            return new User(id, ownOrStaff ? row.getEmail() : null, row.getRole(), shown
                    ? new Profile(row.getFullName(), row.getPhone(), row.getLicenseNumber(), row.getLicenseExpiresOn()) : null,
                    // P9: public; the first word of the full name (up to the first space), null until a profile is saved
                    row.getFullName() == null ? null : row.getFullName().split(" ", -1)[0]);
        }
    }

    /** P9: only for this user, STAFF and ADMIN (and always in AuthPayload.user); for anybody else FORBIDDEN. */
    @DgsData(parentType = "User", field = "email")
    public String userEmail(DgsDataFetchingEnvironment dfe) {
        User user = dfe.getSource();
        if (user.email() == null) {
            throw new BusinessException("FORBIDDEN", "only this user and the staff see the email");
        }
        return user.email();
    }

    public record Profile(String fullName, String phone, String licenseNumber, String licenseExpiresOn) {}

    public record AuthPayload(String token, User user) {}

    private AuthPayload payload(UserRow row) {
        String id = Long.toString(row.getId());
        return new AuthPayload(tokens.issue(id, row.getRole(), clock.instant()), User.of(row, new Tokens.Identity(id, row.getRole())));
    }

    private static BusinessException invalidCredentials() {
        return new BusinessException("INVALID_CREDENTIALS", "Email or password is incorrect.");
    }

    /** Who is asking, or null for a missing, malformed, expired or forged token. */
    private Tokens.Identity viewer(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String authorization = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        return tokens.identity(Bearer.token(authorization), clock.instant());
    }

    private static BusinessException unauthenticated() {
        return new BusinessException("UNAUTHENTICATED", "sign in first");
    }

    @DgsQuery
    public User me(DgsDataFetchingEnvironment dfe) {
        Tokens.Identity viewer = viewer(dfe);
        return viewer == null ? null : find(viewer.sub(), viewer);
    }

    @DgsMutation
    public User updateProfile(DgsDataFetchingEnvironment dfe) {
        Tokens.Identity viewer = viewer(dfe);
        if (viewer == null) {
            throw unauthenticated();
        }
        Map<String, String> input = dfe.getArgument("input");
        String number = input.get("licenseNumber");
        String expires = input.get("licenseExpiresOn");
        User saved;
        try {
            long id = Ids.parse(viewer.sub()).getAsLong();
            String fullName = Texts.clean(input.get("fullName"), ProfileRules.NAME_MAX);
            String phone = Texts.clean(input.get("phone"), ProfileRules.PHONE_MAX);
            String licence = number == null ? null : Texts.clean(number, ProfileRules.LICENSE_MAX);
            String expiresOn = expires == null ? null : ProfileRules.checkDate(expires);
            // Read before the commit, as 2python's UPDATE ... RETURNING: afterwards another tab may have saved again.
            saved = tx.execute(status -> users.saveProfile(id, fullName, phone, licence, expiresOn) == 0 ? null : find(viewer.sub(), viewer));
        } catch (IllegalArgumentException e) {
            throw new BusinessException("INVALID_PROFILE", "A profile field is not valid.");
        }
        if (saved == null) { // the token outlived its account
            throw unauthenticated();
        }
        return saved;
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
    public User userEntity(Map<String, Object> representation, DgsDataFetchingEnvironment dfe) {
        // As 2python's str(id): a JSON integer is read as its decimal text, then the same canonical check (review PR #2 round 3)
        Object id = representation.get("id");
        if (id instanceof Integer || id instanceof Long || id instanceof java.math.BigInteger) {
            id = id.toString();
        }
        return id instanceof String s ? find(s, viewer(dfe)) : null;
    }

    private User find(String id, Tokens.Identity viewer) {
        java.util.OptionalLong parsed = Ids.parse(id);
        return parsed.isEmpty() ? null : users.findById(parsed.getAsLong()).map(row -> User.of(row, viewer)).orElse(null);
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
