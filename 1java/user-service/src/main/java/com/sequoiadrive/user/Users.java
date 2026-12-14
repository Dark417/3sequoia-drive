package com.sequoiadrive.user;

import java.util.Optional;
import org.springframework.data.jpa.repository.JpaRepository;

/** Java/Spring-specific: Spring Data JPA writes the queries. */
interface Users extends JpaRepository<UserRow, Long> {
    Optional<UserRow> findByEmail(String email);
}
