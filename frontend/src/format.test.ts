import { expect, test } from 'vitest';
import { decodePolyline } from './features/map/polyline';
import { nextFullHour } from './features/trip-form/trip';
import { formatDuration, formatLocalTime, formatMiles, formatTime } from './format';

test('durations carry minutes into hours', () => {
  expect(formatDuration(3599)).toBe('1 h');
  expect(formatDuration(5400)).toBe('1 h 30 min');
  expect(formatDuration(0)).toBe('0 min');
});

test('a short stretch of risk is never shown as zero miles', () => {
  expect(formatMiles(0.3)).toBe('under 1 mi');
  expect(formatMiles(1003.4)).toBe('1,003 mi');
});

test('arrival uses the clock of the place, not of this device', () => {
  expect(formatTime('2026-12-30T14:20:00Z', 'America/Chicago')).toMatch(/8:20\sAM CST$/);
  expect(formatTime('2026-12-30T14:20:00Z', 'America/Denver')).toMatch(/7:20\sAM MST$/);
});

test('departure is shown exactly as entered', () => {
  expect(formatLocalTime('2026-12-30T08:00')).toMatch(/Dec 30, 8:00\sAM$/);
});

test('the default departure is the next whole hour, across midnight too', () => {
  expect(nextFullHour(new Date(2026, 11, 31, 23, 15))).toBe('2027-01-01T00:00');
});

test('decodes the example from the polyline format description', () => {
  expect(decodePolyline('_p~iF~ps|U_ulLnnqC_mqNvxq`@')).toEqual([
    [38.5, -120.2],
    [40.7, -120.95],
    [43.252, -126.453],
  ]);
});
