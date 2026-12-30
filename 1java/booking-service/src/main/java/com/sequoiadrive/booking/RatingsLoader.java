package com.sequoiadrive.booking;

import com.netflix.graphql.dgs.DgsDataLoader;
import java.time.Clock;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.CompletionStage;
import org.dataloader.MappedBatchLoader;

/** P10, card D6: one loader per request, so the gateway's many Vehicle representations become one GROUP BY (2python: _ratings). */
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
}
