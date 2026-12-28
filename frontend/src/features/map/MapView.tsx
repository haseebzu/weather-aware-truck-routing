import { Map as MapLibreMap, NavigationControl, setWorkerUrl } from 'maplibre-gl';
import type { MapMouseEvent } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { useEffect, useRef, useState } from 'react';
import type { Route, TripAnalysis } from '../../api/types';
import { useAppStore } from '../../store/useAppStore';
import { CheckpointPopup } from './CheckpointPopup';
import { CHECKPOINT_LAYERS, ROUTE_HIT_LAYER, addLayers, selectRoute, showAnalysis } from './layers';
import { Legend } from './Legend';
import { MapError } from './MapError';
import { useForecastHour } from './useForecastHour';

setWorkerUrl(workerUrl);

const STYLE_URL = 'https://tiles.openfreemap.org/styles/liberty';
const CONTIGUOUS_US: [number, number, number, number] = [-125, 24, -66.5, 49.5];
const ATTRIBUTION =
  'Routes: <a href="https://openrouteservice.org">openrouteservice</a> by HeiGIT, ' +
  '<a href="https://project-osrm.org">OSRM</a> | ' +
  'Weather: <a href="https://open-meteo.com">Open-Meteo</a>';

const NARROW_MAP_PX = 640;

interface Props {
  analysis: TripAnalysis | undefined;
  route: Route | undefined;
}

export default function MapView({ analysis, route }: Props) {
  const container = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<MapLibreMap | null>(null);
  const [hasFailed, setHasFailed] = useState(false);
  const openCheckpoint = useAppStore((state) => state.openCheckpoint);

  useEffect(() => {
    // Throws without WebGL, which the error boundary handles.
    const created = new MapLibreMap({
      container: container.current!,
      style: STYLE_URL,
      bounds: CONTIGUOUS_US,
      attributionControl: { compact: true, customAttribution: ATTRIBUTION },
      dragRotate: false,
      pitchWithRotate: false,
    });
    let isReady = false;
    created.addControl(new NavigationControl({ showCompass: false }), 'top-right');
    created.touchZoomRotate.disableRotation();
    created.on('error', () => setHasFailed(!isReady));
    created.on('load', () => {
      isReady = true;
      setHasFailed(false);
      if (created.getContainer().clientWidth < NARROW_MAP_PX) collapseAttribution(created);
      addLayers(created);
      created.on('click', handleClick);
      created.on('mousemove', (event) => {
        created.getCanvas().style.cursor = featureAt(event) ? 'pointer' : '';
      });
      setMap(created);
    });
    return () => created.remove();
  }, []);

  useEffect(() => {
    if (map) showAnalysis(map, analysis);
  }, [map, analysis]);

  useEffect(() => {
    if (map) selectRoute(map, route?.id ?? '');
  }, [map, route]);

  useForecastHour(map, route);

  const checkpoint =
    openCheckpoint &&
    analysis?.routes.find(({ id }) => id === openCheckpoint.routeId)?.checkpoints[
      openCheckpoint.index
    ];

  return (
    <div className="map">
      <div ref={container} className="map-canvas" role="region" aria-label="Route map" />
      {hasFailed && <MapError />}
      {analysis && <Legend />}
      {map && checkpoint && <CheckpointPopup map={map} checkpoint={checkpoint} />}
    </div>
  );
}

/** MapLibre opens the credits at first. On a phone they would cover the legend. */
function collapseAttribution(map: MapLibreMap) {
  const credits = map.getContainer().querySelector('.maplibregl-ctrl-attrib');
  credits?.classList.remove('maplibregl-compact-show');
  credits?.removeAttribute('open');
}

/** The checkpoint or route under the pointer. Checkpoints win, and have a finger-sized target. */
function featureAt({ target, point }: MapMouseEvent) {
  const margin = 8;
  const [checkpoint] = target.queryRenderedFeatures(
    [
      [point.x - margin, point.y - margin],
      [point.x + margin, point.y + margin],
    ],
    { layers: CHECKPOINT_LAYERS },
  );
  return checkpoint ?? target.queryRenderedFeatures(point, { layers: [ROUTE_HIT_LAYER] })[0];
}

function handleClick(event: MapMouseEvent) {
  const feature = featureAt(event);
  const store = useAppStore.getState();
  if (!feature) {
    store.closeCheckpoint();
    return;
  }
  const { routeId, index } = feature.properties;
  if (index === undefined) store.pickRoute(routeId);
  else store.showCheckpoint(routeId, index);
}
