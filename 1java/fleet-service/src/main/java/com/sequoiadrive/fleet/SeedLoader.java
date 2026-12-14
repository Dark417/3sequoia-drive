package com.sequoiadrive.fleet;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import java.io.IOException;
import java.io.InputStream;
import java.util.HashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.SmartInitializingSingleton;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;
import org.springframework.transaction.support.TransactionTemplate;

/**
 * Loads contracts/seed/fleet.json (packed into the jar as seed/fleet.json) when {@code locations} is empty, so a
 * second start changes nothing. Runs before the web server opens its port, so /healthz means "seeded".
 */
@Component
class SeedLoader implements SmartInitializingSingleton {
    private static final Logger log = LoggerFactory.getLogger(SeedLoader.class);

    private final TransactionTemplate transaction;
    private final ObjectMapper json;

    @PersistenceContext
    private EntityManager em;

    SeedLoader(TransactionTemplate transaction, ObjectMapper json) {
        this.transaction = transaction;
        this.json = json;
    }

    @Override
    public void afterSingletonsInstantiated() {
        transaction.executeWithoutResult(status -> load());
    }

    void load() {
        if (em.createQuery("select count(l) from Location l", Long.class).getSingleResult() > 0) {
            return;
        }
        JsonNode seed;
        try (InputStream in = new ClassPathResource("seed/fleet.json").getInputStream()) {
            seed = json.readTree(in);
        } catch (IOException e) {
            throw new IllegalStateException("cannot read seed/fleet.json", e);
        }
        Map<Long, Location> locations = new HashMap<>();
        for (JsonNode n : seed.get("locations")) {
            Location l = new Location(n.get("id").asLong(), n.get("code").asText(), n.get("name").asText(),
                    n.get("city").asText(), n.get("state").asText());
            locations.put(l.getId(), l);
            em.persist(l);
        }
        for (JsonNode n : seed.get("vehicles")) {
            em.persist(new Vehicle(n.get("id").asLong(), n.get("make").asText(), n.get("model").asText(),
                    n.get("year").asInt(), n.get("vehicleClass").asText(), n.get("seats").asInt(),
                    n.get("transmission").asText(), n.get("dailyRateCents").asInt(),
                    locations.get(n.get("locationId").asLong())));
        }
        log.info("seeded {} locations and {} vehicles", locations.size(), seed.get("vehicles").size());
    }
}
