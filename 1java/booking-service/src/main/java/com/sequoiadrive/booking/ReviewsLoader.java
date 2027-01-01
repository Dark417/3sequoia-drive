package com.sequoiadrive.booking;

import com.netflix.graphql.dgs.DgsDataLoader;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import org.dataloader.MappedBatchLoader;

/**
 * One loader per request, shared by Reservation.myReview and Reservation.reviews: the reviews of a page of reservations are one query
 * (2python: _reservation_reviews). Review PR #16 round 2, finding 2.
 */
@DgsDataLoader(name = ReviewsLoader.NAME)
public class ReviewsLoader implements MappedBatchLoader<String, List<ReviewRow>> {
    static final String NAME = "reservationReviews";

    private final Reviews reviews;

    ReviewsLoader(Reviews reviews) {
        this.reviews = reviews;
    }

    @Override
    public CompletionStage<Map<String, List<ReviewRow>>> load(Set<String> reservationIds) {
        return CompletableFuture.completedFuture(reviews.ofReservations(reservationIds));
    }
}
