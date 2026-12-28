import { useEffect, useRef } from 'react';
import type { TripAnalysis } from '../../api/types';
import { formatDuration, formatMiles } from '../../format';

const HEADINGS = {
  NO_SAFE_ROUTE: 'Do not travel. Delay departure.',
  INCOMPLETE: 'No recommendation: weather data is missing',
};

interface Props {
  analysis: TripAnalysis;
  onRetry: () => void;
}

export function RecommendationBanner({ analysis, onRetry }: Props) {
  const { status, route_id, least_risky_route_id, reason } = analysis.recommendation;
  const route = analysis.routes.find(({ id }) => id === (route_id ?? least_risky_route_id));

  // The form has just been hidden, so move keyboard and screen reader users to the result.
  const banner = useRef<HTMLElement>(null);
  useEffect(() => banner.current?.focus({ preventScroll: true }), []);

  return (
    <section
      ref={banner}
      tabIndex={-1}
      className={`banner ${status.toLowerCase()}`}
      aria-labelledby="recommendation"
    >
      {status === 'RECOMMENDED' && route ? (
        <>
          <p className="banner-kicker">Recommended</p>
          <h2 id="recommendation">{route.name}</h2>
          <p className="banner-figures">
            {formatDuration(route.duration_s)} · {formatMiles(route.distance_miles)}
          </p>
        </>
      ) : (
        <h2 id="recommendation">{HEADINGS[status as keyof typeof HEADINGS]}</h2>
      )}
      <p>{reason}</p>
      {status === 'NO_SAFE_ROUTE' && route && <p>Least risky, not recommended: {route.name}</p>}
      {status === 'INCOMPLETE' && (
        <>
          <p>Unknown is not the same as safe. Try again in a minute.</p>
          <button type="button" className="secondary" onClick={onRetry}>
            Try again
          </button>
        </>
      )}
    </section>
  );
}
