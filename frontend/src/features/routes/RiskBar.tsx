import type { Route } from '../../api/types';
import { formatMiles } from '../../format';
import { LEVEL_ORDER, RISK_LEVELS } from '../../risk';
import { RiskBadge } from './RiskBadge';

/** Miles at each risk level, as a bar and as text. */
export function RiskBar({ miles }: { miles: Route['summary']['miles_by_level'] }) {
  const levels = LEVEL_ORDER.filter((level) => miles[level] > 0);
  return (
    <>
      <span className="risk-bar" aria-hidden="true">
        {levels.map((level) => (
          <span
            key={level}
            className={level === 'UNKNOWN' ? 'unknown' : undefined}
            style={{ flexGrow: miles[level], background: RISK_LEVELS[level].color }}
          />
        ))}
      </span>
      <span className="risk-miles">
        {levels.map((level) => (
          <span key={level}>
            <RiskBadge level={level} /> {RISK_LEVELS[level].label} {formatMiles(miles[level])}
          </span>
        ))}
      </span>
    </>
  );
}
