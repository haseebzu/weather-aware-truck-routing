import type { Forecast, Place, TripAnalysis, TripPlan, TripRequest } from './types';

const BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000';

export class ApiError extends Error {
  readonly code: string;
  /** One message per invalid field, such as { departure_local: "..." }. */
  readonly fields: Record<string, string>;

  constructor(code: string, message: string, fields: Record<string, string> = {}) {
    super(message);
    this.code = code;
    this.fields = fields;
  }
}

/** Start a sleeping server before the first real request. That request reports any failure. */
export function wakeServer(): void {
  fetch(`${BASE_URL}/api/health`).catch(() => {});
}

/** Step 1: find the routes and learn which forecasts they need. */
export function planTrip(trip: TripRequest, signal: AbortSignal): Promise<TripPlan> {
  return post('/api/trips/plan', trip, signal);
}

/** Step 2: score the same trip with the downloaded forecasts. */
export function analyzeTrip(
  trip: TripRequest,
  forecasts: Forecast[],
  signal: AbortSignal,
): Promise<TripAnalysis> {
  return post('/api/trips/analyze', { ...trip, forecasts }, signal);
}

function post<T>(path: string, body: unknown, signal: AbortSignal): Promise<T> {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  });
}

export async function searchPlaces(query: string, signal: AbortSignal): Promise<Place[]> {
  const path = `/api/geocode?q=${encodeURIComponent(query)}`;
  return (await request<{ results: Place[] }>(path, { signal })).results;
}

async function request<T>(path: string, options: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE_URL + path, options);
  } catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError('NETWORK', 'The server cannot be reached. Check your connection.');
  }
  const body = await response.json().catch(() => null);
  if (response.ok && body) return body as T;

  const error = body?.error;
  throw new ApiError(
    error?.code ?? 'SERVER_ERROR',
    error?.message ?? 'The server returned an unexpected response.',
    error?.fields,
  );
}
