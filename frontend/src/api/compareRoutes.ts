import { analyzeTrip, planTrip } from './client';
import type { TripAnalysis, TripRequest } from './types';
import { downloadForecasts } from './weather';

export interface Comparison {
  analysis: TripAnalysis;
  /** Why some weather is missing, or null. */
  weatherProblem: string | null;
}

/** The server finds the routes, the browser downloads their weather, the server scores them. */
export async function compareRoutes(trip: TripRequest, signal: AbortSignal): Promise<Comparison> {
  const { weather } = await planTrip(trip, signal);
  const { forecasts, problem } = await downloadForecasts(weather, signal);
  return { analysis: await analyzeTrip(trip, forecasts, signal), weatherProblem: problem };
}
