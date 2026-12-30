import { formatMoney } from './format';

/** P7: one line of a price, in the order of contracts/graphql/booking.graphqls. */
export interface LineItem {
  kind: string;
  optionCode: string | null;
  quantity: number;
  amountCents: number;
}
export interface RentalOption {
  code: string;
  name: string;
  dailyPriceCents: number;
  maxQuantity: number;
}
export const LINE_ITEMS = 'lineItems { kind optionCode quantity amountCents }';
export const RENTAL_OPTIONS = 'rentalOptions { code name dailyPriceCents maxQuantity }';

const NAMES: Record<string, string> = {
  RENTAL: 'Rental',
  WEEKLY_DISCOUNT: 'Weekly discount',
  MONTHLY_DISCOUNT: 'Monthly discount',
  ONE_WAY_FEE: 'One-way fee',
  AIRPORT_FEE: 'Airport fee',
  TAX: 'Tax',
};

/** `Rental`, `Insurance`, `Child seat × 2`. */
export function lineItemName(item: LineItem, options: RentalOption[]): string {
  if (item.kind !== 'OPTION') return NAMES[item.kind] ?? item.kind;
  const name = options.find((o) => o.code === item.optionCode)?.name ?? item.optionCode ?? 'Option';
  return item.quantity > 1 ? `${name} × ${item.quantity}` : name;
}

/** The simulated cards (card D7): there is never a card number. */
export const CARDS = [
  { method: 'TEST_APPROVED', name: 'Test card, approved' },
  { method: 'TEST_DECLINED', name: 'Test card, declined' },
  { method: 'TEST_TIMEOUT', name: 'Test card, bank does not answer' },
];

const PAYMENTS: Record<string, string> = { AUTHORIZED: 'Authorized', CAPTURED: 'Captured', CHARGED: 'Charged', VOIDED: 'Released' };

export function paymentName(kind: string): string {
  return PAYMENTS[kind] ?? kind;
}

const TEXT: Record<string, string> = {
  PAYMENT_DECLINED: 'The card was declined. Nothing is booked; choose another card.',
  PAYMENT_TIMEOUT: 'The bank did not answer. Nothing is booked or charged; please try again.',
  INVALID_OPTION: 'One of the options is not possible. Reload the page and choose again.',
  LOCATION_NOT_FOUND: 'The drop-off location no longer exists. Choose another one.',
};

/** Fixed text for the error codes of P7; null for any other code. */
export function priceErrorText(code: string | undefined, newTotalCents?: unknown): string | null {
  if (code === 'PRICE_CHANGED')
    return `The price has changed${typeof newTotalCents === 'number' ? ` to ${formatMoney(newTotalCents)}` : ''}. Nothing is booked; look at the new price and confirm again.`;
  return (code && TEXT[code]) || null;
}
