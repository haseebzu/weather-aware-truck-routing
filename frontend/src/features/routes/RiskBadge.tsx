import type { RiskLevel } from '../../api/types';
import { RISK_LEVELS } from '../../risk';

/** The coloured letter that stands for a level everywhere, including on the map. */
export function RiskBadge({ level }: { level: RiskLevel }) {
  const { color, ink, letter } = RISK_LEVELS[level];
  return (
    <span className="risk-badge" style={{ background: color, color: ink }} aria-hidden="true">
      {letter}
    </span>
  );
}
