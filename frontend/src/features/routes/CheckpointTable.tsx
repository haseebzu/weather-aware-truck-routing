import type { Route } from '../../api/types';
import { formatTime } from '../../format';
import { RISK_LEVELS } from '../../risk';
import { useAppStore } from '../../store/useAppStore';
import { RiskBadge } from './RiskBadge';

/** The map's checkpoints as text, for keyboard and screen reader users and for quick reading. */
export function CheckpointTable({ route }: { route: Route }) {
  const showCheckpoint = useAppStore((state) => state.showCheckpoint);
  return (
    <details className="checkpoints">
      <summary>
        {route.checkpoints.length} checkpoints on {route.name}
      </summary>
      <table>
        <thead>
          <tr>
            <th scope="col">Mile</th>
            <th scope="col">Arrival</th>
            <th scope="col">Risk</th>
          </tr>
        </thead>
        <tbody>
          {route.checkpoints.map((checkpoint, index) => (
            <tr key={checkpoint.mile}>
              <td>
                <button
                  type="button"
                  className="link"
                  aria-label={`Show mile ${Math.round(checkpoint.mile)} on the map`}
                  onClick={() => showCheckpoint(route.id, index)}
                >
                  {Math.round(checkpoint.mile).toLocaleString('en-US')}
                </button>
              </td>
              <td>{formatTime(checkpoint.eta_utc, checkpoint.timezone)}</td>
              <td>
                <RiskBadge level={checkpoint.risk.level} />{' '}
                {RISK_LEVELS[checkpoint.risk.level].label}
                {checkpoint.risk.level !== 'LOW' && <small>{checkpoint.risk.cause_text}</small>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
