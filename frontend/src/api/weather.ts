import type { Cell, Forecast, WeatherRequest } from './types';

/**
 * Downloads forecasts from Open-Meteo. The browser does this rather than the server, because the
 * free limit is per IP address and the server's address is shared with other apps.
 * The values are passed on untouched: the server checks them and calculates every risk.
 */

const FORECAST_URL = 'https://api.open-meteo.com/v1/forecast';
const BATCH_SIZE = 100;
const RETRY_DELAY_MS = 1000;
const TIMEOUT_MS = 20_000;
const CACHE_MS = 30 * 60 * 1000;

type Location = Omit<Forecast, keyof Cell>;

interface Download {
  /** Cells that could not be downloaded are left out, so the server treats them as unknown. */
  forecasts: Forecast[];
  /** What went wrong, for the driver, or null if every cell was downloaded. */
  problem: string | null;
}

class LimitError extends Error {}

const cache = new Map<string, { location: Location; expires: number }>();

export async function downloadForecasts(
  { cells, params }: WeatherRequest,
  signal: AbortSignal,
): Promise<Download> {
  const query = new URLSearchParams(
    Object.entries(params).map(([name, value]) => [name, String(value)]),
  );
  const keyOf = ({ lat, lon }: Cell) => `${lat},${lon},${query}`;

  for (const [key, { expires }] of cache) if (expires <= Date.now()) cache.delete(key);
  const missing = cells.filter((cell) => !cache.has(keyOf(cell)));

  async function download(batch: Cell[]): Promise<unknown> {
    try {
      const locations = await fetchWithRetry(batch, query, signal);
      const expires = Date.now() + CACHE_MS;
      batch.forEach((cell, i) => cache.set(keyOf(cell), { location: locations[i], expires }));
      return null;
    } catch (error) {
      signal.throwIfAborted();
      return error;
    }
  }
  const errors = (await Promise.all(inBatches(missing).map(download))).filter(Boolean);

  return {
    forecasts: cells.flatMap((cell) => {
      const cached = cache.get(keyOf(cell));
      return cached ? [{ lat: cell.lat, lon: cell.lon, ...cached.location }] : [];
    }),
    problem: describe(errors),
  };
}

async function fetchWithRetry(
  batch: Cell[],
  query: URLSearchParams,
  signal: AbortSignal,
): Promise<Location[]> {
  try {
    return await fetchBatch(batch, query, signal);
  } catch (error) {
    // Asking again straight away cannot help once a limit is reached.
    if (signal.aborted || error instanceof LimitError) throw error;
    await new Promise((resolve) => setTimeout(resolve, RETRY_DELAY_MS));
    signal.throwIfAborted();
    return fetchBatch(batch, query, signal);
  }
}

async function fetchBatch(
  batch: Cell[],
  query: URLSearchParams,
  signal: AbortSignal,
): Promise<Location[]> {
  const url = new URL(FORECAST_URL);
  url.search = String(query);
  url.searchParams.set('latitude', String(batch.map(({ lat }) => lat)));
  url.searchParams.set('longitude', String(batch.map(({ lon }) => lon)));

  const response = await fetch(url, {
    signal: AbortSignal.any([signal, AbortSignal.timeout(TIMEOUT_MS)]),
  });
  if (response.status === 429) {
    const body = await response.json().catch(() => null);
    throw new LimitError(typeof body?.reason === 'string' ? body.reason : '');
  }
  if (!response.ok) throw new Error(`Open-Meteo returned ${response.status}`);

  const body = await response.json();
  const locations: Location[] = Array.isArray(body) ? body : [body]; // one place is not a list
  if (locations.length !== batch.length) throw new Error('Open-Meteo returned other places');
  // Places come back in request order, but with slightly different coordinates.
  return locations.map(({ hourly_units, hourly }) => ({ hourly_units, hourly }));
}

function inBatches(cells: Cell[]): Cell[][] {
  const batches = [];
  for (let i = 0; i < cells.length; i += BATCH_SIZE) batches.push(cells.slice(i, i + BATCH_SIZE));
  return batches;
}

function describe(errors: unknown[]): string | null {
  if (errors.length === 0) return null;
  const limit = errors.find((error) => error instanceof LimitError);
  if (!limit) {
    return 'Some weather could not be downloaded from Open-Meteo, so it is unknown. Check your connection and try again.';
  }
  const reason = limit.message && ` Open-Meteo says: “${limit.message}”`;
  return `The free weather limit for your internet connection has been reached, so some weather is unknown.${reason}`;
}
