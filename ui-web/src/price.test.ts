import { describe, expect, it } from 'vitest';
import { lineItemName, priceErrorText } from './price';

const OPTIONS = [{ code: 'CHILD_SEAT', name: 'Child seat', dailyPriceCents: 900, maxQuantity: 3 }];
const item = (kind: string, optionCode: string | null = null, quantity = 1) => ({ kind, optionCode, quantity, amountCents: 1 });

describe('lineItemName', () => {
  it('names fees and options, and the quantity when it is more than one', () => {
    expect(lineItemName(item('ONE_WAY_FEE'), OPTIONS)).toBe('One-way fee');
    expect(lineItemName(item('OPTION', 'CHILD_SEAT'), OPTIONS)).toBe('Child seat');
    expect(lineItemName(item('OPTION', 'CHILD_SEAT', 2), OPTIONS)).toBe('Child seat × 2');
  });
  it('still says something for what it does not know yet', () => {
    expect(lineItemName(item('NEW_FEE'), OPTIONS)).toBe('NEW_FEE');
    expect(lineItemName(item('OPTION', 'GPS'), OPTIONS)).toBe('GPS');
  });
});

describe('priceErrorText', () => {
  it('gives the new price', () => {
    expect(priceErrorText('PRICE_CHANGED', 6495)).toContain('changed to $64.95');
    expect(priceErrorText('PRICE_CHANGED')).toContain('The price has changed. ');
    expect(priceErrorText('VEHICLE_UNAVAILABLE')).toBeNull();
  });
});
