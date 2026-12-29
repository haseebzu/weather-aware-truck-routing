import { useQuery } from '@tanstack/react-query';
import { Suspense, lazy, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { ApiError } from './api/client';
import { compareRoutes } from './api/compareRoutes';
import type { TripAnalysis, TripRequest } from './api/types';
import { ErrorBoundary } from './ErrorBoundary';
import { MapError } from './features/map/MapError';
import { CheckpointTable } from './features/routes/CheckpointTable';
import { RecommendationBanner } from './features/routes/RecommendationBanner';
import { RouteList } from './features/routes/RouteList';
import { Timeline } from './features/timeline/Timeline';
import { TripForm } from './features/trip-form/TripForm';
import { formatLocalTime } from './format';
import { useAppStore } from './store/useAppStore';
import { WAKING_MESSAGE, useIsSlow } from './useIsSlow';

// Loaded separately, because the map library is most of the code.
const MapView = lazy(() => import('./features/map/MapView'));

const MILES_PER_DEGREE = 69;

export function App() {
  const [trip, setTrip] = useState<TripRequest | null>(null);
  const [isEditing, setIsEditing] = useState(true);
  const form = useRef<HTMLFormElement>(null);
  const pickedRouteId = useAppStore((state) => state.pickedRouteId);
  const reset = useAppStore((state) => state.reset);

  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['analysis', trip],
    queryFn: ({ signal }) => compareRoutes(trip!, signal),
    enabled: trip !== null,
    staleTime: Infinity,
    retry: false, // each step already retries its providers
  });
  const comparison = isFetching || error ? undefined : data;
  const analysis = comparison?.analysis;
  const selected = analysis?.routes.find(
    ({ id }) => id === (pickedRouteId ?? defaultRouteId(analysis)),
  );

  function submit(next: TripRequest) {
    reset();
    setIsEditing(false);
    if (JSON.stringify(next) === JSON.stringify(trip)) void refetch();
    else setTrip(next);
  }

  function edit() {
    flushSync(() => setIsEditing(true)); // a hidden field cannot take focus
    form.current?.querySelector('input')?.focus();
  }

  function cancel() {
    setTrip(null); // the query is no longer used, so its request is aborted
    setIsEditing(true);
  }

  return (
    <div className="app">
      <header>
        <h1>Weather-Aware Truck Routing</h1>
      </header>
      <main className="panel">
        {analysis && trip && !isEditing && (
          <div className="trip-summary">
            <p>
              <strong>
                {trip.origin.label} to {trip.destination.label}
              </strong>
              <span>
                {formatLocalTime(trip.departure_local)} · {trip.load_lb.toLocaleString('en-US')} lb
                · every {trip.interval_miles} mi
              </span>
            </p>
            <button type="button" className="secondary" onClick={edit}>
              Edit trip
            </button>
          </div>
        )}
        <TripForm
          ref={form}
          isHidden={Boolean(analysis) && !isEditing}
          isLoading={isFetching}
          serverErrors={error instanceof ApiError ? error.fields : {}}
          onSubmit={submit}
        />
        <div aria-live="polite">
          {isFetching && <Loading onCancel={cancel} />}
          {error && !isFetching && (
            <div className="notice error" role="alert">
              <p>{error.message}</p>
              {!isInputError(error) && (
                <button type="button" className="secondary" onClick={() => void refetch()}>
                  Try again
                </button>
              )}
            </div>
          )}
          {!trip && (
            <p className="empty">
              Enter a trip to compare up to three truck routes by the weather the driver will meet
              at each point, at the time they reach it.
            </p>
          )}
        </div>
        {analysis && selected && (
          <Results
            analysis={analysis}
            weatherProblem={comparison?.weatherProblem ?? null}
            selectedId={selected.id}
            onRetry={() => void refetch()}
          >
            <CheckpointTable route={selected} />
          </Results>
        )}
      </main>
      <div className="map-area">
        <ErrorBoundary
          fallback={
            <div className="map">
              <MapError />
            </div>
          }
        >
          <Suspense fallback={<div className="map" />}>
            <MapView analysis={analysis} route={selected} />
          </Suspense>
        </ErrorBoundary>
        {analysis && selected && <Timeline heatmap={analysis.heatmap} route={selected} />}
      </div>
    </div>
  );
}

interface ResultsProps {
  analysis: TripAnalysis;
  weatherProblem: string | null;
  selectedId: string;
  onRetry: () => void;
  children: React.ReactNode;
}

function Results({ analysis, weatherProblem, selectedId, onRetry, children }: ResultsProps) {
  const cellMiles = Math.round(analysis.heatmap.cell_size_deg * MILES_PER_DEGREE);
  return (
    <>
      <RecommendationBanner analysis={analysis} onRetry={onRetry} />
      {weatherProblem && <p className="notice warning">{weatherProblem}</p>}
      {analysis.warnings.map((warning) => (
        <p key={warning} className="notice warning">
          {warning}
        </p>
      ))}
      <RouteList analysis={analysis} selectedId={selectedId} />
      {children}
      <p className="fine-print">
        Arrival times assume continuous driving, without rest breaks. Weather is read from forecast
        cells about {cellMiles} miles across. Check official road closures and warnings before
        leaving.
      </p>
    </>
  );
}

function Loading({ onCancel }: { onCancel: () => void }) {
  const isSlow = useIsSlow(true);
  return (
    <div className="loading">
      <p>
        <strong>Finding routes and checking the weather along them</strong>
        <span>{isSlow ? WAKING_MESSAGE : 'This usually takes 5 to 10 seconds.'}</span>
      </p>
      <div className="skeleton" />
      <div className="skeleton" />
      <button type="button" className="secondary" onClick={onCancel}>
        Cancel
      </button>
    </div>
  );
}

function defaultRouteId({ recommendation, routes }: TripAnalysis): string {
  return recommendation.route_id ?? recommendation.least_risky_route_id ?? routes[0].id;
}

/** Trying again cannot fix these; the trip itself has to change. */
function isInputError(error: Error): boolean {
  return (
    error instanceof ApiError &&
    ['INVALID_INPUT', 'NO_ROUTE', 'OUTSIDE_FORECAST'].includes(error.code)
  );
}
