import { useEffect, useState } from 'react';

const SLOW_AFTER_MS = 5000;

/** The free host stops the API when idle, so the first request can take about a minute. */
export const WAKING_MESSAGE = 'The server may be waking up. This can take about a minute.';

/** Tell whether a wait has lasted long enough to need an explanation. */
export function useIsSlow(isWaiting: boolean): boolean {
  const [isSlow, setIsSlow] = useState(false);
  useEffect(() => {
    if (!isWaiting) return;
    const timer = setTimeout(() => setIsSlow(true), SLOW_AFTER_MS);
    return () => {
      clearTimeout(timer);
      setIsSlow(false);
    };
  }, [isWaiting]);
  return isSlow;
}
