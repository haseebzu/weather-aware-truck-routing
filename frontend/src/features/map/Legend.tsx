import { LEVEL_ORDER, RISK_LEVELS } from '../../risk';
import { RiskBadge } from '../routes/RiskBadge';

export function Legend() {
  return (
    <section className="legend" aria-label="Map legend">
      <h2>Risk level</h2>
      <ul>
        {LEVEL_ORDER.map((level) => (
          <li key={level}>
            <RiskBadge level={level} /> {RISK_LEVELS[level].label}
          </li>
        ))}
      </ul>
      <p>
        <span>
          <b>Circles:</b> on arrival
        </span>
        <span>
          <b>Shading:</b> at slider time
        </span>
      </p>
    </section>
  );
}
