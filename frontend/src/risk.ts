import type { RiskLevel } from './api/types';

/**
 * How each level is shown. The backend decides the level; this file only names and colours it.
 * A letter always goes with the colour, so risk never depends on colour alone.
 */
export const RISK_LEVELS: Record<
  RiskLevel,
  { label: string; letter: string; color: string; ink: string }
> = {
  LOW: { label: 'Low', letter: 'L', color: '#3aa981', ink: '#14202b' },
  MODERATE: { label: 'Moderate', letter: 'M', color: '#f0c63a', ink: '#14202b' },
  HIGH: { label: 'High', letter: 'H', color: '#e8762b', ink: '#14202b' },
  SEVERE: { label: 'Severe', letter: 'S', color: '#b3182f', ink: '#ffffff' },
  NO_TRAVEL: { label: 'No Travel', letter: 'X', color: '#3f1147', ink: '#ffffff' },
  UNKNOWN: { label: 'Unknown', letter: '?', color: '#ffffff', ink: '#14202b' },
};

export const LEVEL_ORDER = Object.keys(RISK_LEVELS) as RiskLevel[];

/** The heatmap sends levels as numbers, and null for unknown. */
export const levelName = (level: number | null): RiskLevel =>
  level === null ? 'UNKNOWN' : LEVEL_ORDER[level];
