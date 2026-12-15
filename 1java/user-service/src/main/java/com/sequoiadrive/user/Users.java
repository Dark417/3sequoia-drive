package com.sequoiadrive.user;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.transaction.annotation.Transactional;

/** Java/Spring-specific: Spring Data JPA writes the queries. */
interface Users extends JpaRepository<UserRow, Long> {
    Optional<UserRow> findByEmail(String email);

    /** The whole profile in one UPDATE of these columns only; 0 when there is no such account. */
    @Transactional
    @Modifying
    @Query("update UserRow u set u.fullName = ?2, u.phone = ?3, u.licenseNumber = ?4, u.licenseExpiresOn = ?5 where u.id = ?1")
    int saveProfile(long id, String fullName, String phone, String licenseNumber, String licenseExpiresOn);
}
