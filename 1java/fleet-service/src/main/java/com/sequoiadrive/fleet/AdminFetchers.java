package com.sequoiadrive.fleet;

import com.netflix.graphql.dgs.DgsComponent;
import com.netflix.graphql.dgs.DgsDataFetchingEnvironment;
import com.netflix.graphql.dgs.DgsMutation;
import com.netflix.graphql.dgs.DgsQuery;
import com.netflix.graphql.dgs.context.DgsContext;
import com.sequoiadrive.common.Bearer;
import com.sequoiadrive.common.BusinessException;
import com.sequoiadrive.common.Tokens;
import com.sequoiadrive.common.UncodedException;
import java.time.Clock;

/** The operations of contracts/graphql/fleet.graphqls marked "Admin only" (P6). Each one calls {@link #adminOnly} first. */
@DgsComponent
public class AdminFetchers {
    private final Tokens tokens;
    private final Clock clock;

    AdminFetchers(Tokens tokens, Clock clock) {
        this.tokens = tokens;
        this.clock = clock;
    }

    /** UNAUTHENTICATED, then FORBIDDEN unless the token says ADMIN. A bad, expired or forged token is nobody. */
    private void adminOnly(DgsDataFetchingEnvironment dfe) {
        // Java/Spring-specific: the headers of this GraphQL request (DGS request data, not a servlet thread-local).
        var request = DgsContext.getRequestData(dfe);
        String header = request == null || request.getHeaders() == null ? null : request.getHeaders().getFirst("Authorization");
        Tokens.Identity who = tokens.identity(Bearer.token(header), clock.instant());
        if (who == null) {
            throw new BusinessException("UNAUTHENTICATED", "sign in first");
        }
        if (!who.isAdmin()) {
            throw new BusinessException("FORBIDDEN", "only an admin can do this");
        }
    }

    /** The tasks of P6 replace these one by one. */
    private Object notYet(DgsDataFetchingEnvironment dfe) {
        adminOnly(dfe);
        throw new UncodedException("not implemented yet", null);
    }

    @DgsQuery
    public Object adminVehicles(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object addVehicle(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object updateVehicle(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object retireVehicle(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object restoreVehicle(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object addLocation(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object updateLocation(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsQuery
    public Object classRates(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object setClassRate(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object clearClassRate(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsQuery
    public Object maintenance(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object addMaintenance(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }

    @DgsMutation
    public Object endMaintenance(DgsDataFetchingEnvironment dfe) {
        return notYet(dfe);
    }
}
