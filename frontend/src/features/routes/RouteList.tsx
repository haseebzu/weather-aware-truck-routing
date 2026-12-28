import type { Route, TripAnalysis } from '../../api/types';
import { formatDuration, formatMiles, formatTime } from '../../format';
import { useAppStore } from '../../store/useAppStore';
import { RiskBar } from './RiskBar';

interface Props {
  analysis: TripAnalysis;
  selectedId: string;
}

export function RouteList({ analysis, selectedId }: Props) {
  const { routes, recommendation } = analysis;
  const fastest = Math.min(...routes.map((route) => route.duration_s));
  const ordered = [...routes].sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0));

  return (
    <section aria-labelledby="routes-heading">
      <h2 id="routes-heading">Compare routes</h2>
      <ul className="route-list">
        {ordered.map((route) => (
          <li key={route.id}>
            <RouteCard
              route={route}
              extraSeconds={route.duration_s - fastest}
              tag={
                route.id === recommendation.route_id
                  ? 'Recommended'
                  : route.id === recommendation.least_risky_route_id
                    ? 'Least risky'
                    : null
              }
              isSelected={route.id === selectedId}
            />
          </li>
        ))}
      </ul>
    </section>
  );
}

interface CardProps {
  route: Route;
  extraSeconds: number;
  tag: string | null;
  isSelected: boolean;
}

function RouteCard({ route, extraSeconds, tag, isSelected }: CardProps) {
  const pickRoute = useAppStore((state) => state.pickRoute);
  const arrival = route.checkpoints[route.checkpoints.length - 1];
  const average = route.summary.average_risk;

  return (
    <button
      type="button"
      className="route-card"
      aria-pressed={isSelected}
      onClick={() => pickRoute(route.id)}
    >
      <span className="route-title">
        <strong>{route.name}</strong>
        {tag && <span className="tag">{tag}</span>}
      </span>
      <span className="route-figures">
        <strong>{formatDuration(route.duration_s)}</strong>
        <span>{formatMiles(route.distance_miles)}</span>
        <span>{extraSeconds >= 60 ? `+${formatDuration(extraSeconds)}` : 'Fastest'}</span>
      </span>
      <RiskBar miles={route.summary.miles_by_level} />
      <span className="route-details">
        Arrives {formatTime(arrival.eta_utc, arrival.timezone)}
        {average !== null && ` · Average risk ${average.toFixed(1)} of 4`}
      </span>
    </button>
  );
}
