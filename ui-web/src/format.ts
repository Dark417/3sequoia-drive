export const CLASSES = ['ECONOMY', 'COMPACT', 'MIDSIZE', 'FULLSIZE', 'SUV', 'LUXURY', 'MINIVAN', 'TRUCK'] as const;

export function formatRate(cents: number): string {
  const dollars = cents / 100;
  return `$${cents % 100 === 0 ? dollars : dollars.toFixed(2)}/day`;
}

export function formatClass(vehicleClass: string): string {
  return vehicleClass === 'SUV' ? 'SUV' : vehicleClass.charAt(0) + vehicleClass.slice(1).toLowerCase();
}

export function formatLocation(location: { name: string; code: string }): string {
  return `${location.name} (${location.code})`;
}

export function formatCount(n: number): string {
  return `${n} ${n === 1 ? 'vehicle' : 'vehicles'}`;
}
