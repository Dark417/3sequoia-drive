package com.sequoiadrive.booking;

import jakarta.persistence.Convert;
import jakarta.persistence.Entity;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;

/**
 * P10: one side's review of a COMPLETED reservation. Never changed; an Admin only hides it (card D4). Whether it is public is decided
 * when it is read ({@link Reviews#isPublic}), not stored. Same table as 2python's models.Review.
 */
@Entity
@Table(name = "reviews")
public class ReviewRow {
    @Id
    @GeneratedValue(strategy = GenerationType.IDENTITY)
    private Long id;
    private String reservationId;
    private String authorRole; // CUSTOMER or HOST (ReviewRole)
    private String authorId;
    private int stars;
    private String text;
    @Convert(converter = UtcDateTimeText.class)
    private Instant createdAt;
    private boolean hidden;

    protected ReviewRow() {}

    ReviewRow(String reservationId, String authorRole, String authorId, int stars, String text, Instant createdAt) {
        this.reservationId = reservationId;
        this.authorRole = authorRole;
        this.authorId = authorId;
        this.stars = stars;
        this.text = text;
        this.createdAt = createdAt;
    }

    public Long getId() { return id; }
    public String getReservationId() { return reservationId; }
    public String getAuthorRole() { return authorRole; }
    public String getAuthorId() { return authorId; }
    public int getStars() { return stars; }
    public String getText() { return text; }
    public Instant getCreatedAt() { return createdAt; }
    public boolean isHidden() { return hidden; }
    void hide() { hidden = true; }
}
