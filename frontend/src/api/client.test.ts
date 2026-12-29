import { afterEach, expect, test, vi } from 'vitest';
import { wakeServer } from './client';

afterEach(() => vi.unstubAllGlobals());

test('waking the server calls the health check and ignores a failure', async () => {
  const fetchMock = vi.fn().mockRejectedValue(new TypeError('offline'));
  vi.stubGlobal('fetch', fetchMock);

  wakeServer();
  await Promise.resolve(); // an unhandled rejection would fail the test run

  expect(fetchMock).toHaveBeenCalledExactlyOnceWith('http://localhost:8000/api/health');
});
