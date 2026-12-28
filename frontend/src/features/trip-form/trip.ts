import type { Place, TripRequest } from '../../api/types';

export const INTERVALS = [10, 25, 50];
export const MAX_LOAD_LB = 80_000;

export interface FormValues {
  originText: string;
  origin: Place | null;
  destinationText: string;
  destination: Place | null;
  departure: string;
  load: string;
  interval: number;
}

export type FormErrors = Partial<Record<'origin' | 'destination' | 'departure' | 'load', string>>;

const DENVER = { label: 'Denver, Colorado', lat: 39.73924, lon: -104.98486 };
const CHICAGO = { label: 'Chicago, Illinois', lat: 41.87556, lon: -87.62442 };

export const EXAMPLE_TRIP: Partial<FormValues> = {
  originText: DENVER.label,
  origin: DENVER,
  destinationText: CHICAGO.label,
  destination: CHICAGO,
  load: '42000',
  interval: 25,
};

/** Catch simple mistakes before calling the server, which checks everything again. */
export function validate(values: FormValues): { trip: TripRequest | null; errors: FormErrors } {
  const errors: FormErrors = {};
  const { origin, destination, departure } = values;
  const load = Number(values.load);

  if (!origin) errors.origin = 'Choose an origin from the suggestions.';
  if (!destination) errors.destination = 'Choose a destination from the suggestions.';
  if (!departure) errors.departure = 'Enter a departure date and time.';
  if (values.load.trim() === '' || Number.isNaN(load)) {
    errors.load = 'Enter the load weight.';
  } else if (load < 0 || load > MAX_LOAD_LB) {
    errors.load = 'Enter a weight from 0 to 80,000 lb.';
  }

  if (!origin || !destination || Object.keys(errors).length > 0) return { trip: null, errors };
  return {
    trip: {
      origin,
      destination,
      departure_local: departure,
      load_lb: load,
      interval_miles: values.interval,
    },
    errors,
  };
}

/** The next whole hour on this device's clock, in the format of a datetime-local input. */
export function nextFullHour(now = new Date()): string {
  const time = new Date(now);
  time.setHours(time.getHours() + 1, 0, 0, 0);
  const pad = (value: number) => String(value).padStart(2, '0');
  const date = [time.getFullYear(), pad(time.getMonth() + 1), pad(time.getDate())].join('-');
  return `${date}T${pad(time.getHours())}:00`;
}
