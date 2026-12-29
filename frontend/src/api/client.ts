import type { Place, TripAnalysis, TripRequest } from './types';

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

export function analyzeTrip(trip: TripRequest, signal: AbortSignal): Promise<TripAnalysis> {
  return request('/api/trips/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(trip),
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
