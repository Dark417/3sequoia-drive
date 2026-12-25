package com.sequoiadrive.booking;

import jakarta.persistence.Embeddable;

/** P7: one line of a reservation's price, as booked. Its position is the order of the contract; see {@link Reservation}. */
@Embeddable
class LineItem {
    private String kind;
    private String optionCode;
    private int quantity;
    private long amountCents;

    protected LineItem() {}

    LineItem(Pricing.Item item) {
        this.kind = item.kind();
        this.optionCode = item.optionCode();
        this.quantity = item.quantity();
        this.amountCents = item.amountCents();
    }

    Pricing.Item item() {
        return new Pricing.Item(kind, amountCents, optionCode, quantity);
    }
}
