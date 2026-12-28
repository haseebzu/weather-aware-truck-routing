import { Marker } from 'maplibre-gl';
import type { Map as MapLibreMap } from 'maplibre-gl';
import { useEffect } from 'react';
import type { Route } from '../../api/types';
import { useAppStore } from '../../store/useAppStore';
import { showHeatmapHour } from './heatmap';

const TRUCK_ICON =
  '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor" aria-hidden="true">' +
  '<path d="M1 5h13v11H9.8a2.8 2.8 0 0 0-5.6 0H1zM15 8h4l4 4.5V16h-1.2a2.8 2.8 0 0 0-5.6 0H15z"/>' +
  '<circle cx="7" cy="17" r="2"/><circle cx="19" cy="17" r="2"/></svg>';

/**
 * Show the slider's hour on the map: the shaded cells and the truck's estimated position.
 *
 * This listens to the store directly, so moving the slider never renders the map component. However
 * often the slider moves, the map changes at most once per frame.
 */
export function useForecastHour(map: MapLibreMap | null, route: Route | undefined): void {
  useEffect(() => {
    if (!map || !route) return;

    const element = document.createElement('div');
    element.className = 'truck';
    element.innerHTML = TRUCK_ICON;
    const truck = new Marker({ element });

    let shownHour: number | null = null;
    let frame = 0;

    function draw() {
      frame = 0;
      const { hour } = useAppStore.getState();
      const [lat, lon] = route!.hourly_positions[hour];
      truck.setLngLat([lon, lat]);
      showHeatmapHour(map!, hour, shownHour);
      shownHour = hour;
    }

    draw();
    truck.addTo(map);
    element.setAttribute('role', 'img');
    element.setAttribute('aria-label', 'Estimated truck position');
    const unsubscribe = useAppStore.subscribe((state) => {
      if (state.hour !== shownHour && !frame) frame = requestAnimationFrame(draw);
    });

    return () => {
      unsubscribe();
      cancelAnimationFrame(frame);
      truck.remove();
    };
  }, [map, route]);
}
