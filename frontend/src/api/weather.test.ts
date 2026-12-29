import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { WeatherRequest } from './types';
import { downloadForecasts } from './weather';

const fetchMock = vi.fn<typeof fetch>();
const LOCATION = {
  latitude: 39.69, // not quite the requested place, as in real responses
  hourly_units: { rain: 'inch' },
  hourly: { time: ['2026-12-30T14:00'], rain: [0.1] },
};
const signal = () => new AbortController().signal;
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const latitudes = (call: number) =>
  new URL(String(fetchMock.mock.calls[call][0])).searchParams.get('latitude')!.split(',');

let tripNumber = 0;

/** Each request is for different hours, so tests do not share cached forecasts. */
function weather(count: number): WeatherRequest {
  return {
    cells: Array.from({ length: count }, (_, i) => ({ lat: 30 + i, lon: -100.5 })),
    params: { hourly: ['rain', 'snowfall'], start_hour: `trip ${++tripNumber}` },
  };
}

/** Answer a request with one forecast for each place it asks for. */
async function answer(url: Parameters<typeof fetch>[0]) {
  const count = new URL(String(url)).searchParams.get('latitude')!.split(',').length;
  return json(count === 1 ? LOCATION : Array(count).fill(LOCATION));
}

beforeEach(() => {
  vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 100 });
  vi.stubGlobal('fetch', fetchMock);
  fetchMock.mockImplementation(answer);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

test('cells are requested in batches of 100 with the parameters from the server', async () => {
  const { forecasts, problem } = await downloadForecasts(weather(201), signal());

  expect([0, 1, 2].map((call) => latitudes(call).length)).toEqual([100, 100, 1]);
  const url = new URL(String(fetchMock.mock.calls[0][0]));
  expect(url.host).toBe('api.open-meteo.com');
  expect(url.searchParams.get('hourly')).toBe('rain,snowfall');
  expect(problem).toBeNull();
  expect(forecasts).toHaveLength(201);
  expect(forecasts[200]).toEqual({
    lat: 230,
    lon: -100.5,
    hourly_units: LOCATION.hourly_units,
    hourly: LOCATION.hourly,
  });
});

test('forecasts are kept for 30 minutes, for the same place and hours only', async () => {
  const trip = weather(2);
  await downloadForecasts(trip, signal());
  await downloadForecasts(trip, signal());
  expect(fetchMock).toHaveBeenCalledTimes(1);

  await downloadForecasts(weather(2), signal());
  expect(fetchMock).toHaveBeenCalledTimes(2);

  vi.setSystemTime(Date.now() + 31 * 60 * 1000);
  await downloadForecasts(trip, signal());
  expect(fetchMock).toHaveBeenCalledTimes(3);
});

test.each([
  ['a network error', () => Promise.reject(new TypeError('Failed to fetch'))],
  ['a server error', async () => json({}, 503)],
  ['the wrong number of places', async () => json([LOCATION])],
])('%s is retried once', async (_, failure) => {
  fetchMock.mockImplementationOnce(failure);
  const { forecasts, problem } = await downloadForecasts(weather(2), signal());

  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(forecasts).toHaveLength(2);
  expect(problem).toBeNull();
});

test('a batch that fails twice is left out, without losing the others', async () => {
  fetchMock.mockImplementation(async (url) => {
    const response = await answer(url);
    return new URL(String(url)).searchParams.get('latitude')!.startsWith('130')
      ? json({}, 500)
      : response;
  });
  const { forecasts, problem } = await downloadForecasts(weather(150), signal());

  expect(fetchMock).toHaveBeenCalledTimes(3);
  expect(forecasts).toHaveLength(100);
  expect(problem).toContain('could not be downloaded');
});

test('a limit is not retried, and only missing cells are requested next time', async () => {
  const trip = weather(150);
  fetchMock
    .mockImplementationOnce(answer)
    .mockImplementationOnce(async () => json({ error: true, reason: 'Too many.' }, 429));
  const first = await downloadForecasts(trip, signal());

  expect(fetchMock).toHaveBeenCalledTimes(2);
  expect(first.forecasts).toHaveLength(100);
  expect(first.problem).toContain('limit for your internet connection has been reached');
  expect(first.problem).toContain('Too many.');

  const second = await downloadForecasts(trip, signal());
  expect(latitudes(2)).toHaveLength(50);
  expect(second.forecasts).toHaveLength(150);
  expect(second.problem).toBeNull();
});

test('cancelling stops the download and the retry', async () => {
  const controller = new AbortController();
  fetchMock.mockImplementation(async () => {
    setTimeout(() => controller.abort(), 100); // while waiting to retry
    throw new TypeError('Failed to fetch');
  });

  await expect(downloadForecasts(weather(2), controller.signal)).rejects.toThrow(/abort/i);
  expect(fetchMock).toHaveBeenCalledTimes(1);
});
