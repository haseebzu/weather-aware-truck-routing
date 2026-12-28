import { useEffect, useState } from 'react';
import type { Route, TripAnalysis } from '../../api/types';
import { formatMiles, formatTime } from '../../format';
import { RISK_LEVELS, levelName } from '../../risk';
import { LAST_HOUR, useAppStore } from '../../store/useAppStore';
import { RiskBadge } from '../routes/RiskBadge';

const HOUR_MS = 3_600_000;
const PLAY_STEP_MS = 350;

interface Props {
  heatmap: TripAnalysis['heatmap'];
  route: Route;
}

/** Choose the hour shown by the map's shading. Only this component renders when it changes. */
export function Timeline({ heatmap, route }: Props) {
  const hour = useAppStore((state) => state.hour);
  const setHour = useAppStore((state) => state.setHour);
  const [isPlaying, setIsPlaying] = useState(false);
  const isAtEnd = hour === LAST_HOUR;

  useEffect(() => {
    if (!isPlaying) return;
    const timer = setInterval(() => {
      const next = useAppStore.getState().hour + 1;
      if (next <= LAST_HOUR) setHour(next);
      if (next >= LAST_HOUR) setIsPlaying(false);
    }, PLAY_STEP_MS);
    return () => clearInterval(timer);
  }, [isPlaying, setHour]);

  function togglePlay() {
    if (!isPlaying && isAtEnd) setHour(0);
    setIsPlaying(!isPlaying);
  }

  const time = Date.parse(heatmap.start_utc) + hour * HOUR_MS;
  const passed = route.checkpoints.filter(({ eta_utc }) => Date.parse(eta_utc) <= time);
  const last = passed[passed.length - 1] ?? route.checkpoints[0];
  const hasArrived = passed.length === route.checkpoints.length;

  const clock = formatTime(new Date(time).toISOString(), last.timezone);
  let progress = `Truck past mile ${Math.floor(last.mile).toLocaleString('en-US')}`;
  if (hour === 0) progress = 'Truck departs';
  else if (hasArrived) progress = `Truck has arrived, ${formatMiles(route.distance_miles)}`;
  else if (isAtEnd) progress += ', arriving after the slider ends';

  const worst = levelName(heatmap.worst_levels[hour]);

  return (
    <section className="timeline" aria-label="Forecast time">
      <button type="button" className="play" onClick={togglePlay}>
        <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden="true">
          <path d={isPlaying ? 'M6 5h4v14H6zM14 5h4v14h-4z' : 'M8 5v14l11-7z'} />
        </svg>
        <span className="visually-hidden">{isPlaying ? 'Pause' : 'Play'}</span>
      </button>
      <div className="timeline-text">
        <strong>{clock}</strong>
        <span>{progress}</span>
        <span>
          Worst weather on the map: <RiskBadge level={worst} /> {RISK_LEVELS[worst].label}
        </span>
      </div>
      <div className="timeline-range">
        <input
          type="range"
          min={0}
          max={LAST_HOUR}
          value={hour}
          aria-label="Hours after departure"
          aria-valuetext={`${clock}, ${hour} hours after departure. ${progress}. Worst weather on the map: ${RISK_LEVELS[worst].label}`}
          onChange={(event) => setHour(event.target.valueAsNumber)}
        />
        <div aria-hidden="true">
          {[0, 12, 24, 36, 48].map((mark) => (
            <span key={mark}>{mark === 0 ? 'Depart' : `+${mark} h`}</span>
          ))}
        </div>
      </div>
    </section>
  );
}
