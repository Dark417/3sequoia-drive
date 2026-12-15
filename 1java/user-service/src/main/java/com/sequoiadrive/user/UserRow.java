package com.sequoiadrive.user;

import jakarta.persistence.Column;
import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/** A row of `users`, as 2python's user_service/models.py: email trimmed and lowercased, unique. */
@Entity
@Table(name = "users")
public class UserRow {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;

    @Column(nullable = false, unique = true)
    private String email;

    @Column(name = "password_hash", nullable = false)
    private String passwordHash;

    @Convert(converter = UtcDateTimeText.class)
    @Column(name = "created_at", nullable = false)
    private Instant createdAt;

    // Written by the database default and UserStartup only: never by an entity insert or update.
    @Column(nullable = false, insertable = false, updatable = false)
    private String role = "CUSTOMER";

    // The profile; saved once updateProfile succeeded, that is when fullName is set. Dates are YYYY-MM-DD text, as SQLite keeps them.
    @Column(name = "full_name")
    private String fullName;
    private String phone;
    @Column(name = "license_number")
    private String licenseNumber;
    @Column(name = "license_expires_on")
    private String licenseExpiresOn;

    protected UserRow() {}

    UserRow(String email, String passwordHash, Instant createdAt) {
        this.email = email;
        this.passwordHash = passwordHash;
        this.createdAt = createdAt;
    }

    public Long getId() {
        return id;
    }

    public String getEmail() {
        return email;
    }

    String getPasswordHash() {
        return passwordHash;
    }

    String getRole() {
        return role;
    }

    String getFullName() {
        return fullName;
    }

    String getPhone() {
        return phone;
    }

    String getLicenseNumber() {
        return licenseNumber;
    }

    String getLicenseExpiresOn() {
        return licenseExpiresOn;
    }
}
