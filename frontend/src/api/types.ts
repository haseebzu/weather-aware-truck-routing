/** The shapes sent and received by the Django API. See ARCHITECTURE.md, section 9. */

export type RiskLevel = 'LOW' | 'MODERATE' | 'HIGH' | 'SEVERE' | 'NO_TRAVEL' | 'UNKNOWN';

export type LatLon = [lat: number, lon: number];

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface TripRequest {
  origin: Place;
  destination: Place;
  /** Clock time at the origin, such as "2026-12-30T08:00". */
  departure_local: string;
  load_lb: number;
  interval_miles: number;
}

export interface Cell {
  lat: number;
  lon: number;
}

/** The forecasts a trip needs. `params` is passed to Open-Meteo unchanged. */
export interface WeatherRequest {
  cells: Cell[];
  params: Record<string, string | string[]>;
}

export interface TripPlan {
  weather: WeatherRequest;
}

/** One cell's forecast, exactly as Open-Meteo sent it. Only the server looks inside. */
export interface Forecast extends Cell {
  hourly_units: unknown;
  hourly: unknown;
}

export interface Checkpoint {
  mile: number;
  represented_miles: number;
  lat: number;
  lon: number;
  eta_utc: string;
  timezone: string;
  weather: {
    wind_mph: number | null;
    gust_mph: number | null;
    rain_in_hr: number | null;
    snow_in_hr: number | null;
  };
  risk: { level: RiskLevel; cause: string | null; cause_text: string };
}

export interface Route {
  id: string;
  name: string;
  rank: number | null;
  distance_miles: number;
  duration_s: number;
  /** Encoded polyline. */
  geometry: string;
  hourly_positions: LatLon[];
  summary: {
    average_risk: number | null;
    miles_by_level: Record<RiskLevel, number>;
  };
  checkpoints: Checkpoint[];
}

export interface Recommendation {
  status: 'RECOMMENDED' | 'NO_SAFE_ROUTE' | 'INCOMPLETE';
  route_id: string | null;
  least_risky_route_id: string | null;
  reason: string;
}

export interface TripAnalysis {
  recommendation: Recommendation;
  routes: Route[];
  heatmap: {
    start_utc: string;
    cell_size_deg: number;
    cells: { lat: number; lon: number; levels: (number | null)[] }[];
    /** The highest level among all cells at each hour. */
    worst_levels: (number | null)[];
  };
  warnings: string[];
}
