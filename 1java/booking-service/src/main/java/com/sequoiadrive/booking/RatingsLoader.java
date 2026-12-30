package com.sequoiadrive.booking;

import com.netflix.graphql.dgs.DgsDataLoader;
import java.time.Clock;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import org.dataloader.MappedBatchLoader;

/**
 * P10, card D6: one loader per request, so the gateway's many Vehicle representations become one GROUP BY (2python: _ratings).
 * {@link Customers}: the same for the customers of a host's reservations (P10-F3).
 */
@DgsDataLoader(name = RatingsLoader.NAME)
public class RatingsLoader implements MappedBatchLoader<String, Reviews.Rating> {
    static final String NAME = "ratings";

    private final Reviews reviews;
    private final Clock clock;

    RatingsLoader(Reviews reviews, Clock clock) {
        this.reviews = reviews;
        this.clock = clock;
    }

    @Override
    public CompletionStage<Map<String, Reviews.Rating>> load(Set<String> vehicleIds) {
        return CompletableFuture.completedFuture(reviews.ratings(vehicleIds, clock.instant()));
    }

    /** Reservation.customerRating: hosts' public reviews of these customers. */
    @DgsDataLoader(name = Customers.NAME)
    public static class Customers implements MappedBatchLoader<String, Reviews.Rating> {
        static final String NAME = "customerRatings";

        private final Reviews reviews;
        private final Clock clock;

        Customers(Reviews reviews, Clock clock) {
            this.reviews = reviews;
            this.clock = clock;
        }

        @Override
        public CompletionStage<Map<String, Reviews.Rating>> load(Set<String> customerIds) {
            return CompletableFuture.completedFuture(reviews.customerRatings(customerIds, clock.instant()));
        }
    }
}
