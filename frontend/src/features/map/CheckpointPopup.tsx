import { Popup } from 'maplibre-gl';
import type { Map as MapLibreMap } from 'maplibre-gl';
import { useEffect, useState } from 'react';
import { createPortal } from 'react-dom';
import type { Checkpoint } from '../../api/types';
import { formatTime } from '../../format';
import { RISK_LEVELS } from '../../risk';
import { useAppStore } from '../../store/useAppStore';
import { RiskBadge } from '../routes/RiskBadge';

/** A map popup whose content is rendered by React. */
export function CheckpointPopup({ map, checkpoint }: { map: MapLibreMap; checkpoint: Checkpoint }) {
  const [container] = useState(() => document.createElement('div'));
  const close = useAppStore((state) => state.closeCheckpoint);
  const { lat, lon } = checkpoint;

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const popup = new Popup({
      maxWidth: '260px',
      offset: 10,
      closeOnClick: false, // MapView handles clicks on the map
    })
      .setLngLat([lon, lat])
      .setDOMContent(container)
      .addTo(map);
    function handleClose() {
      close();
      opener?.focus(); // back to the table row for keyboard users
    }
    popup.on('close', handleClose);
    if (!map.getBounds().contains([lon, lat])) map.jumpTo({ center: [lon, lat] });
    moveIntoView(map, popup);
    return () => {
      popup.off('close', handleClose); // removing it to show another checkpoint is not a close
      popup.remove();
    };
  }, [map, container, lat, lon, close]);

  const { weather, risk } = checkpoint;
  return createPortal(
    <div className="popup">
      <p className="popup-title">
        <RiskBadge level={risk.level} /> <strong>{RISK_LEVELS[risk.level].label} risk</strong>
      </p>
      {risk.level !== 'LOW' && <p>{risk.cause_text}</p>}
      <dl>
        <dt>Mile</dt>
        <dd>{checkpoint.mile.toLocaleString('en-US')}</dd>
        <dt>Arrival</dt>
        <dd>{formatTime(checkpoint.eta_utc, checkpoint.timezone)}</dd>
        <dt>Wind</dt>
        <dd>{amount(weather.wind_mph, 'mph')}</dd>
        <dt>Gusts</dt>
        <dd>{amount(weather.gust_mph, 'mph')} (not scored)</dd>
        <dt>Rain</dt>
        <dd>{amount(weather.rain_in_hr, 'in/hr')}</dd>
        <dt>Snow</dt>
        <dd>{amount(weather.snow_in_hr, 'in/hr')}</dd>
      </dl>
    </div>,
    container,
  );
}

/** Pan just enough to show the whole popup, which matters on a phone's small map. */
function moveIntoView(map: MapLibreMap, popup: Popup) {
  const margin = 16;
  const box = popup.getElement().getBoundingClientRect();
  const area = map.getContainer().getBoundingClientRect();
  const overflow = (start: number, end: number, areaStart: number, areaEnd: number) =>
    Math.min(0, start - areaStart - margin) || Math.max(0, end - areaEnd + margin);
  const x = overflow(box.left, box.right, area.left, area.right);
  const y = overflow(box.top, box.bottom, area.top, area.bottom);
  if (x || y) map.panBy([x, y]);
}

/** Not rounded: "55 mph" for 54.7 mph would seem to contradict its risk level. */
function amount(value: number | null, unit: string): string {
  return value === null ? 'Unknown' : `${value} ${unit}`;
}
