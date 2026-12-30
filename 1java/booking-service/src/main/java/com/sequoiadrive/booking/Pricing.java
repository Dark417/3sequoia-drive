package com.sequoiadrive.booking;

import java.time.Duration;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;

/** Quote and time rules (Design Doc 4.5), the same as 2python's pricing.py. Pure: the caller passes {@code now}. */
public final class Pricing {
    private static final long MICROS_PER_DAY = Duration.ofDays(1).toNanos() / 1000;
    private static final Duration MAX_RENTAL = Duration.ofDays(30);

    private static final int TAX = 825; // basis points: 8.25 %
    static final long ONE_WAY_FEE = 7500;

    /** GraphQL type {@code RentalOption} (P7). */
    public record Option(String code, String name, int dailyPriceCents, int maxQuantity) {}

    static final List<Option> OPTIONS = List.of(new Option("INSURANCE", "Insurance", 1500, 1), new Option("CHILD_SEAT", "Child seat", 900, 3),
            new Option("EXTRA_DRIVER", "Extra driver", 1200, 3));

    /** GraphQL type {@code LineItem} (P7); the rules are in contracts/graphql/booking.graphqls. */
    public record Item(String kind, long amountCents, String optionCode, int quantity) {
        Item(String kind, long amountCents) {
            this(kind, amountCents, null, 1);
        }
    }

    public record Price(int days, long dailyRateCents, long subtotalCents, long taxCents, long totalCents, List<Item> items) {}

    /** P7. {@code options}: code to quantity, as {@link #chosenOptions} gives them. The fees are 0 when there is none. */
    public record Extras(Map<String, Integer> options, long oneWayFeeCents, long airportFeeCents) {
        static final Extras NONE = new Extras(Map.of(), 0, 0);
    }

    /** An OptionInput of the contract. */
    record Choice(String code, int quantity) {}

    /** Code to quantity; IllegalArgumentException for an unknown code, one that is given twice, or a quantity that is not possible. */
    static Map<String, Integer> chosenOptions(List<Choice> given) {
        Map<String, Integer> chosen = new HashMap<>();
        for (Choice c : given) {
            int most = OPTIONS.stream().filter(o -> o.code().equals(c.code())).mapToInt(Option::maxQuantity).findFirst().orElse(0);
            if (c.quantity() < 1 || c.quantity() > most || chosen.put(c.code(), c.quantity()) != null) {
                throw new IllegalArgumentException(c.code());
            }
        }
        return chosen;
    }

    private Pricing() {}

    /** The API speaks in whole seconds; drop fractions so the hold, the row and the output agree. */
    public static Instant wholeSeconds(Instant t) {
        return t.truncatedTo(ChronoUnit.SECONDS);
    }

    /** The error code of the first broken rule, in the contract's order; empty when the times are fine. */
    public static Optional<String> validateTimes(Instant pickupAt, Instant returnAt, Instant now) {
        if (!returnAt.isAfter(pickupAt)) {
            return Optional.of("INVALID_DATES");
        }
        if (pickupAt.isBefore(now)) {
            return Optional.of("PICKUP_IN_PAST");
        }
        if (Duration.between(pickupAt, returnAt).compareTo(MAX_RENTAL) > 0) {
            return Optional.of("RENTAL_TOO_LONG");
        }
        return Optional.empty();
    }

    private static long percent(long cents, int basisPoints) {
        return Math.floorDiv(cents * basisPoints + 5000, 10000); // half up, integers only
    }

    /** Card D3: 10 % of the whole rental from 7 days on, 20 % from 28 days on. */
    private static Item discount(int days, long rentalCents) {
        if (days >= 28) {
            return new Item("MONTHLY_DISCOUNT", -percent(rentalCents, 2000));
        }
        return new Item("WEEKLY_DISCOUNT", days >= 7 ? -percent(rentalCents, 1000) : 0);
    }

    public static Price quote(long dailyRateCents, Instant pickupAt, Instant returnAt) {
        return quote(dailyRateCents, pickupAt, returnAt, Extras.NONE);
    }

    /** Days are real hours / 24 rounded up, at least 1 (73 h is 4 days, also across a daylight-saving change). */
    public static Price quote(long dailyRateCents, Instant pickupAt, Instant returnAt, Extras extras) {
        long micros = ChronoUnit.MICROS.between(pickupAt, returnAt);
        int days = (int) Math.max(1, -Math.floorDiv(-micros, MICROS_PER_DAY));
        long subtotal = days * dailyRateCents;
        List<Item> items = new ArrayList<>();
        items.add(new Item("RENTAL", subtotal));
        items.add(discount(days, subtotal));
        for (Option o : OPTIONS) {
            Integer quantity = extras.options().get(o.code());
            if (quantity != null) {
                items.add(new Item("OPTION", (long) days * o.dailyPriceCents() * quantity, o.code(), quantity));
            }
        }
        items.add(new Item("ONE_WAY_FEE", extras.oneWayFeeCents()));
        items.add(new Item("AIRPORT_FEE", extras.airportFeeCents()));
        items.removeIf(i -> i.amountCents() == 0 && !i.kind().equals("RENTAL"));
        long beforeTax = items.stream().mapToLong(Item::amountCents).sum();
        long tax = percent(beforeTax, TAX); // card D6: on everything, after the discount
        items.add(new Item("TAX", tax));
        return new Price(days, dailyRateCents, subtotal, tax, beforeTax + tax, List.copyOf(items));
    }
}
