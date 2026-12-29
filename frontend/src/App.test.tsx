import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { App } from './App';
import type { TripAnalysis } from './api/types';
import { AppError, ErrorBoundary } from './ErrorBoundary';
import { useAppStore } from './store/useAppStore';
import { PLAN, analysis, route } from './test/fixtures';

// jsdom has no WebGL, so the map is checked in a real browser instead.
const renderMap = vi.fn(() => null);
vi.mock('./features/map/MapView', () => ({ default: () => renderMap() }));

const fetchMock = vi.fn<typeof fetch>();

beforeEach(() => {
  vi.stubGlobal('fetch', fetchMock);
  useAppStore.getState().reset();
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  fetchMock.mockReset();
});

function openApp() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <App />
    </QueryClientProvider>,
  );
  return userEvent.setup();
}

/** Answer both steps: the plan, then the analysis. */
function answerTrip(result: TripAnalysis) {
  fetchMock.mockResolvedValueOnce(json(PLAN)).mockResolvedValueOnce(json(result));
}

/** An error or a failed response is the answer to the first step. */
async function submitExample(response: Response | Error | TripAnalysis) {
  if (response instanceof Error) fetchMock.mockRejectedValueOnce(response);
  else if (response instanceof Response) fetchMock.mockResolvedValueOnce(response);
  else answerTrip(response);
  const user = openApp();
  await user.click(screen.getByRole('button', { name: /fill in an example/i }));
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));
  return user;
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const failure = (code: string, message: string, status: number, fields = {}) =>
  json({ error: { code, message, fields } }, status);

test('an empty form shows what is missing and sends nothing', async () => {
  const user = openApp();
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));

  expect(screen.getByText('Choose an origin from the suggestions.')).toBeTruthy();
  expect(screen.getByText('Choose a destination from the suggestions.')).toBeTruthy();
  expect(screen.getByText('Enter the load weight.')).toBeTruthy();
  expect(fetchMock).not.toHaveBeenCalled();
});

test('an address can be chosen with the keyboard, which clears its error', async () => {
  fetchMock.mockResolvedValue(
    json({
      results: [
        { label: 'Denver, Colorado', lat: 39.7, lon: -105 },
        { label: 'Denver, Iowa', lat: 42.7, lon: -92.3 },
      ],
    }),
  );
  const user = openApp();
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));

  const origin = screen.getByRole<HTMLInputElement>('combobox', { name: 'Origin' });
  await user.type(origin, 'Denver');
  await screen.findByRole('option', { name: 'Denver, Iowa' });
  await user.keyboard('{ArrowDown}{Enter}');

  expect(origin.value).toBe('Denver, Iowa');
  expect(screen.queryByText('Choose an origin from the suggestions.')).toBeNull();
  expect(fetchMock).toHaveBeenCalledTimes(1); // once typing pauses, not once per letter
});

test('the recommended route and its reason come first and are selected', async () => {
  await submitExample(analysis());

  const banner = await screen.findByRole('region', { name: 'Direct route' });
  expect(within(banner).getByText('No Severe or High miles.')).toBeTruthy();
  const card = screen.getByRole('button', { name: /^Direct route/, pressed: true });
  expect(within(card).getByText('Recommended')).toBeTruthy();
});

test('the request matches the API contract', async () => {
  await submitExample(analysis());

  const [url, options] = fetchMock.mock.calls[0];
  expect(String(url)).toMatch(/\/api\/trips\/plan$/);
  const sent = JSON.parse(String(options?.body));
  expect(sent).toEqual({
    origin: { label: 'Denver, Colorado', lat: 39.73924, lon: -104.98486 },
    destination: { label: 'Chicago, Illinois', lat: 41.87556, lon: -87.62442 },
    departure_local: expect.stringMatching(/^\d{4}-\d\d-\d\dT\d\d:00$/),
    load_lb: 42000,
    interval_miles: 25,
  });
  const [nextUrl, nextOptions] = fetchMock.mock.calls[1];
  expect(String(nextUrl)).toMatch(/\/api\/trips\/analyze$/);
  expect(JSON.parse(String(nextOptions?.body))).toEqual({ ...sent, forecasts: [] });
});

test('a weather limit is explained, and the raw forecasts that arrived are still scored', async () => {
  const cells = Array.from({ length: 101 }, (_, i) => ({ lat: 30 + i / 10, lon: -100 }));
  const location = { latitude: 1, hourly_units: { rain: 'inch' }, hourly: { rain: [0.1, null] } };
  const incomplete = analysis({
    recommendation: {
      status: 'INCOMPLETE',
      route_id: null,
      least_risky_route_id: null,
      reason: 'Weather is missing.',
    },
  });
  const plan = { weather: { cells, params: { hourly: ['rain'] } } };
  fetchMock
    .mockResolvedValueOnce(json(plan))
    .mockResolvedValueOnce(json(Array(100).fill(location)))
    .mockResolvedValueOnce(json({ error: true, reason: 'Daily limit.' }, 429))
    .mockResolvedValueOnce(json(incomplete));
  const user = openApp();
  await user.click(screen.getByRole('button', { name: /fill in an example/i }));
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));

  expect(await screen.findByText(/free weather limit for your internet connection/)).toBeTruthy();
  expect(screen.getByText('No recommendation: weather data is missing')).toBeTruthy();
  const { forecasts } = JSON.parse(String(fetchMock.mock.calls[3][1]?.body));
  expect(forecasts).toHaveLength(100);
  expect(forecasts[0]).toEqual({
    lat: 30,
    lon: -100,
    hourly_units: { rain: 'inch' },
    hourly: { rain: [0.1, null] },
  });
});

test('choosing another route selects it and lists its checkpoints', async () => {
  const user = await submitExample(analysis());
  await user.click(await screen.findByRole('button', { name: /^via Salina/ }));

  expect(screen.getByRole('button', { name: /^via Salina/, pressed: true })).toBeTruthy();
  expect(screen.getByText('2 checkpoints on via Salina')).toBeTruthy();
});

test('when no route is safe it says to delay and recommends nothing', async () => {
  await submitExample(
    analysis({
      recommendation: {
        status: 'NO_SAFE_ROUTE',
        route_id: null,
        least_risky_route_id: 'r2',
        reason: 'Every route has No Travel miles.',
      },
      routes: [route('r1', 'Direct route', 'NO_TRAVEL'), route('r2', 'via Salina', 'NO_TRAVEL')],
    }),
  );

  expect(await screen.findByText('Do not travel. Delay departure.')).toBeTruthy();
  expect(screen.getByText('Least risky, not recommended: via Salina')).toBeTruthy();
  expect(screen.queryByText('Recommended')).toBeNull();
});

test('missing weather is shown as unknown, with no recommendation or average', async () => {
  const partial = route('r1', 'Direct route', 'UNKNOWN', { rank: null });
  partial.summary.average_risk = null;
  await submitExample(
    analysis({
      recommendation: {
        status: 'INCOMPLETE',
        route_id: null,
        least_risky_route_id: null,
        reason: 'Weather is missing for part of every route.',
      },
      routes: [partial],
      warnings: ['Weather could not be loaded for some places.'],
    }),
  );

  expect(await screen.findByText('No recommendation: weather data is missing')).toBeTruthy();
  expect(screen.getByText('Weather could not be loaded for some places.')).toBeTruthy();
  expect(screen.getByText('Unknown 50 mi')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Try again' })).toBeTruthy();
  expect(screen.queryByText(/Average risk/)).toBeNull();
  expect(screen.queryByText('Recommended')).toBeNull();
});

test('a server field error appears beside its field', async () => {
  await submitExample(
    failure('OUTSIDE_FORECAST', 'The trip ends after the forecast.', 400, {
      departure_local: 'Leave sooner.',
    }),
  );

  expect(await screen.findByText('Leave sooner.')).toBeTruthy();
  expect(screen.getByRole('alert').textContent).toContain('The trip ends after the forecast.');
  expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull();
});

test('a failed provider can be tried again', async () => {
  const user = await submitExample(failure('ROUTING_UNAVAILABLE', 'Routing is down.', 502));
  expect(await screen.findByText('Routing is down.')).toBeTruthy();

  answerTrip(analysis());
  await user.click(screen.getByRole('button', { name: 'Try again' }));

  expect(await screen.findByRole('region', { name: 'Direct route' })).toBeTruthy();
  expect(screen.queryByText('Routing is down.')).toBeNull();
});

test('an unreachable server gives a clear message', async () => {
  await submitExample(new TypeError('Failed to fetch'));
  expect(
    await screen.findByText('The server cannot be reached. Check your connection.'),
  ).toBeTruthy();
});

test('a slow analysis can be cancelled', async () => {
  fetchMock.mockImplementation(() => new Promise(() => {}));
  const user = openApp();
  await user.click(screen.getByRole('button', { name: /fill in an example/i }));
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));
  await user.click(screen.getByRole('button', { name: 'Cancel' }));

  expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(true);
  expect(screen.getByRole('button', { name: 'Compare routes' })).toBeTruthy();
});

test('moving the slider shows that hour without a request or a page render', async () => {
  await submitExample(analysis());
  const slider = await screen.findByRole('slider', { name: 'Hours after departure' });
  expect(screen.getByText('Truck departs')).toBeTruthy();
  const rendersBefore = renderMap.mock.calls.length;
  const requestsBefore = fetchMock.mock.calls.length;

  for (let hour = 1; hour <= 48; hour++) fireEvent.change(slider, { target: { value: hour } });

  // 48 hours after 14:00 UTC, on the clock of the last checkpoint.
  expect(screen.getByText(/Fri, Jan 1, 8:00\sAM CST/)).toBeTruthy();
  expect(screen.getByText('Truck has arrived, 50 mi')).toBeTruthy();
  expect(renderMap).toHaveBeenCalledTimes(rendersBefore);
  expect(fetchMock).toHaveBeenCalledTimes(requestsBefore);
});

test('play advances the hour, pause holds it, and the end can be replayed', async () => {
  const user = await submitExample(analysis());
  const slider = await screen.findByRole<HTMLInputElement>('slider');

  await user.click(screen.getByRole('button', { name: 'Play' }));
  await waitFor(() => expect(Number(slider.value)).toBeGreaterThanOrEqual(2));
  await user.click(screen.getByRole('button', { name: 'Pause' }));
  const pausedAt = slider.value;
  await new Promise((resolve) => setTimeout(resolve, 500));
  expect(slider.value).toBe(pausedAt);

  fireEvent.change(slider, { target: { value: 47 } });
  await user.click(screen.getByRole('button', { name: 'Play' }));
  expect(await screen.findByRole('button', { name: 'Play' })).toBeTruthy(); // stops at the end
  expect(slider.value).toBe('48');
  await user.click(screen.getByRole('button', { name: 'Play' }));
  expect(Number(slider.value)).toBeLessThan(5);
});

test('focus moves to the first mistake, then to the result, then back to the form', async () => {
  const user = openApp();
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));
  expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Origin' }));

  answerTrip(analysis());
  await user.click(screen.getByRole('button', { name: /fill in an example/i }));
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));
  expect(document.activeElement).toBe(await screen.findByRole('region', { name: 'Direct route' }));

  await user.click(screen.getByRole('button', { name: 'Edit trip' }));
  expect(document.activeElement).toBe(screen.getByRole('combobox', { name: 'Origin' }));
});

test('the timeline puts the shading into words, including unknown weather', async () => {
  const trip = analysis();
  trip.heatmap.worst_levels = [3, null, ...Array(47).fill(0)];
  await submitExample(trip);
  const slider = await screen.findByRole('slider');

  expect(slider.getAttribute('aria-valuetext')).toContain('Worst weather on the map: Severe');
  fireEvent.change(slider, { target: { value: 1 } });
  expect(slider.getAttribute('aria-valuetext')).toContain('Worst weather on the map: Unknown');
});

test('a trip longer than 48 hours says the truck arrives after the slider ends', async () => {
  const trip = analysis();
  trip.routes[0].checkpoints[1].eta_utc = '2027-01-02T00:00:00Z';
  await submitExample(trip);
  fireEvent.change(await screen.findByRole('slider'), { target: { value: 48 } });

  expect(screen.getByText(/arriving after the slider ends/)).toBeTruthy();
});

test('a crash shows a message and a way to reload instead of a blank page', () => {
  vi.spyOn(console, 'error').mockImplementation(() => {}); // React logs the crash
  const Crash = () => {
    throw new Error('bug');
  };
  render(
    <ErrorBoundary fallback={<AppError />}>
      <Crash />
    </ErrorBoundary>,
  );

  expect(screen.getByRole('alert').textContent).toContain('Something went wrong');
  expect(screen.getByRole('button', { name: 'Reload the page' })).toBeTruthy();
});

/** A server that only answers when told to. */
function sleepingServer() {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  let answer!: (response: Response) => void;
  fetchMock.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
  return (body: unknown) => act(async () => answer(json(body)));
}
const pass = (seconds: number) => act(() => vi.advanceTimersByTimeAsync(seconds * 1000));

test('a slow analysis explains the wait and is not given up', async () => {
  const wake = sleepingServer();
  const user = openApp();
  await user.click(screen.getByRole('button', { name: /fill in an example/i }));
  await user.click(screen.getByRole('button', { name: 'Compare routes' }));

  await pass(4);
  expect(screen.queryByText(/server may be waking up/)).toBeNull();
  await pass(2);
  expect(screen.getByText(/server may be waking up/)).toBeTruthy();

  await pass(120);
  expect(fetchMock.mock.calls[0][1]?.signal?.aborted).toBe(false);
  fetchMock.mockResolvedValueOnce(json(analysis()));
  await wake(PLAN);
  expect(await screen.findByRole('region', { name: 'Direct route' })).toBeTruthy();
  expect(screen.queryByText(/server may be waking up/)).toBeNull();
});

test('a slow address search explains the wait and still shows its suggestions', async () => {
  const wake = sleepingServer();
  openApp();
  fireEvent.change(screen.getByRole('combobox', { name: 'Origin' }), {
    target: { value: 'Denver' },
  });
  await screen.findByText('Searching…'); // the wait starts after the pause in typing

  await pass(4);
  expect(screen.getByText('Searching…')).toBeTruthy();
  await pass(2);
  expect(screen.getByText(/server may be waking up/)).toBeTruthy();

  await pass(60);
  await wake({ results: [{ label: 'Denver, Colorado', lat: 39.7, lon: -105 }] });
  expect(await screen.findByRole('option', { name: 'Denver, Colorado' })).toBeTruthy();
  expect(screen.queryByText(/server may be waking up/)).toBeNull();
});
