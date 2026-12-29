import type { Checkpoint, RiskLevel, Route, TripAnalysis, TripPlan } from '../api/types';

/** Made-up data for tests only. */

const NO_MILES = { LOW: 0, MODERATE: 0, HIGH: 0, SEVERE: 0, NO_TRAVEL: 0, UNKNOWN: 0 };

function checkpoint(mile: number, level: RiskLevel): Checkpoint {
  return {
    mile,
    represented_miles: 25,
    lat: 40,
    lon: -100,
    eta_utc: '2026-12-30T14:20:00Z',
    timezone: 'America/Chicago',
    weather: { wind_mph: 40, gust_mph: 50, rain_in_hr: 0, snow_in_hr: 0 },
    risk: { level, cause: 'wind', cause_text: 'Wind 40 mph' },
  };
}

/** A plan that needs no weather, for tests about something else. */
export const PLAN: TripPlan = { weather: { cells: [], params: {} } };

export function route(id: string, name: string, level: RiskLevel, changes?: Partial<Route>): Route {
  return {
    id,
    name,
    rank: Number(id.slice(1)),
    distance_miles: 50,
    duration_s: 3600 * Number(id.slice(1)),
    geometry: '_p~iF~ps|U_ulLnnqC_mqNvxq`@',
    hourly_positions: Array.from({ length: 49 }, () => [40, -100]),
    summary: { average_risk: 1.5, miles_by_level: { ...NO_MILES, [level]: 50 } },
    checkpoints: [checkpoint(0, level), checkpoint(25, level)],
    ...changes,
  };
}

export function analysis(changes?: Partial<TripAnalysis>): TripAnalysis {
  return {
    recommendation: {
      status: 'RECOMMENDED',
      route_id: 'r1',
      least_risky_route_id: null,
      reason: 'No Severe or High miles.',
    },
    routes: [route('r1', 'Direct route', 'LOW'), route('r2', 'via Salina', 'SEVERE')],
    heatmap: {
      start_utc: '2026-12-30T14:00:00Z',
      cell_size_deg: 0.25,
      cells: [],
      worst_levels: Array(49).fill(0),
    },
    warnings: [],
    ...changes,
  };
}
