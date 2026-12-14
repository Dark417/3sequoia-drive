package com.sequoiadrive.user;

import org.springframework.security.crypto.argon2.Argon2PasswordEncoder;

/** Argon2id hashing with argon2-cffi's defaults (2python `PasswordHasher()`): PHC string, salt 16, hash 32, m=65536, t=3, p=4. */
public final class PasswordHashing {

    private static final Argon2PasswordEncoder ENCODER = new Argon2PasswordEncoder(16, 32, 4, 65536, 3);

    private PasswordHashing() {
    }

    public static String hash(String password) {
        return ENCODER.encode(password);
    }

    /** False for a wrong password and for a string that is not an Argon2 hash, as 2python's verify_password. */
    public static boolean verify(String hash, String password) {
        try {
            return ENCODER.matches(password, hash);
        } catch (RuntimeException e) {
            return false;
        }
    }
}
