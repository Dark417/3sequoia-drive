import type { ReactNode } from 'react';
import { formatMoney } from './format';
import { lineItemName, type LineItem, type RentalOption } from './price';

/** Every line of a price as <dt>/<dd> pairs; `testid` is `quote-item` or `trip-item`. */
export default function PriceLines({ items, options, testid, amount }: {
  items: LineItem[];
  options: RentalOption[];
  testid: string;
  /** How the amount of one line is shown; the plain text by default. */
  amount?: (item: LineItem, text: string) => ReactNode;
}) {
  return items.map((item, i) => {
    const text = formatMoney(item.amountCents);
    return [
      <dt key={`n${i}`} data-testid={`${testid}-name`}>{lineItemName(item, options)}</dt>,
      <dd key={`a${i}`} data-testid={`${testid}-amount`}>{amount ? amount(item, text) : text}</dd>,
    ];
  });
}
