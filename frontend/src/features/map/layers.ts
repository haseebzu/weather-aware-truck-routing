import type { Feature, FeatureCollection } from 'geojson';
import { LngLatBounds } from 'maplibre-gl';
import type {
  ExpressionSpecification,
  FilterSpecification,
  GeoJSONSource,
  LineLayerSpecification,
  Map as MapLibreMap,
} from 'maplibre-gl';
import type { RiskLevel, TripAnalysis } from '../../api/types';
import { LEVEL_ORDER, RISK_LEVELS } from '../../risk';
import { CELL_SOURCE, addHeatmapLayers, cellFeatures } from './heatmap';
import { decodePolyline } from './polyline';

export const ROUTE_HIT_LAYER = 'route-hit';
export const CHECKPOINT_LAYERS = ['checkpoint-markers', 'checkpoints', 'checkpoints-other'];

const EMPTY: FeatureCollection = { type: 'FeatureCollection', features: [] };
const SELECTED_COLOR = '#1757b8';
const OTHER_COLOR = '#6b7c8f';

const isSelected = (id: string): FilterSpecification => ['==', ['get', 'routeId'], id];
const isOther = (id: string): FilterSpecification => ['!=', ['get', 'routeId'], id];

/** Add every layer once, with no data. Later changes only replace data or filters. */
export function addLayers(map: MapLibreMap): void {
  for (const level of LEVEL_ORDER) map.addImage(level, drawMarker(level), { pixelRatio: 2 });
  map.addSource(CELL_SOURCE, { type: 'geojson', data: EMPTY });
  // Below the first label, so place names stay readable over the shading.
  addHeatmapLayers(map, map.getStyle().layers.find(({ type }) => type === 'symbol')?.id);
  map.addSource('routes', { type: 'geojson', data: EMPTY });
  map.addSource('checkpoints', { type: 'geojson', data: EMPTY });

  addLine(map, 'route-other', { 'line-color': OTHER_COLOR, 'line-width': sizeByZoom(3, 5) });
  addLine(map, 'route-selected-casing', {
    'line-color': '#ffffff',
    'line-width': sizeByZoom(8, 12),
  });
  addLine(map, 'route-selected', { 'line-color': SELECTED_COLOR, 'line-width': sizeByZoom(6, 8) });
  // Wide and invisible, so a route is easy to click or tap.
  addLine(map, ROUTE_HIT_LAYER, { 'line-width': 18, 'line-opacity': 0 });

  // Every checkpoint is a dot, so closely spaced ones form a coloured trail along the route.
  addDots(map, 'checkpoints-other', sizeByZoom(0.75, 1.75));
  addDots(map, 'checkpoints', sizeByZoom(1.5, 2.75));
  // Lettered markers appear where they fit. The highest risk is placed first.
  map.addLayer({
    id: 'checkpoint-markers',
    type: 'symbol',
    source: 'checkpoints',
    layout: {
      'icon-image': ['get', 'level'],
      'icon-size': ['interpolate', ['linear'], ['zoom'], 3, 0.75, 7, 1],
      'icon-padding': 1,
      'symbol-sort-key': ['-', ['get', 'order']],
    },
  });
  selectRoute(map, '');
}

/** Thinner lines and dots when zoomed out leave the weather shading visible around them. */
function sizeByZoom(far: number, near: number): ExpressionSpecification {
  return ['interpolate', ['linear'], ['zoom'], 4, far, 7, near];
}

function addLine(map: MapLibreMap, id: string, paint: LineLayerSpecification['paint']): void {
  const layout = { 'line-cap': 'round', 'line-join': 'round' } as const;
  map.addLayer({ id, type: 'line', source: 'routes', layout, paint });
}

function addDots(map: MapLibreMap, id: string, radius: ExpressionSpecification): void {
  const colors = LEVEL_ORDER.flatMap((level) => [level, RISK_LEVELS[level].color]);
  map.addLayer({
    id,
    type: 'circle',
    source: 'checkpoints',
    layout: { 'circle-sort-key': ['get', 'order'] }, // higher risk is drawn on top
    paint: {
      'circle-radius': radius,
      'circle-color': [
        'match',
        ['get', 'level'],
        ...colors,
        OTHER_COLOR, // never used, but "match" needs a fallback
      ] as unknown as ExpressionSpecification,
    },
  });
}

/** Draw a level's circle and letter, matching RiskBadge, at twice its size for sharp screens. */
function drawMarker(level: RiskLevel): ImageData {
  const { color, ink, letter } = RISK_LEVELS[level];
  const size = 40;
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = size;
  const context = canvas.getContext('2d')!;
  context.arc(size / 2, size / 2, size / 2 - 2, 0, 2 * Math.PI);
  context.fillStyle = color;
  context.fill();
  context.strokeStyle = '#14202b';
  context.lineWidth = 2.5;
  context.stroke();
  context.fillStyle = ink;
  context.font = '600 23px "IBM Plex Sans", sans-serif';
  context.textAlign = 'center';
  context.textBaseline = 'middle';
  context.fillText(letter, size / 2, size / 2 + 2);
  return context.getImageData(0, 0, size, size);
}

export function showAnalysis(map: MapLibreMap, analysis: TripAnalysis | undefined): void {
  const routes = analysis?.routes ?? [];
  const bounds = new LngLatBounds();

  const lines = routes.map((route): Feature => {
    const coordinates = decodePolyline(route.geometry).map(([lat, lon]) => [lon, lat]);
    coordinates.forEach(([lon, lat]) => bounds.extend([lon, lat]));
    return {
      type: 'Feature',
      properties: { routeId: route.id },
      geometry: { type: 'LineString', coordinates },
    };
  });
  const points = routes.flatMap((route) =>
    route.checkpoints.map((checkpoint, index): Feature => ({
      type: 'Feature',
      properties: {
        routeId: route.id,
        index,
        level: checkpoint.risk.level,
        order: LEVEL_ORDER.indexOf(checkpoint.risk.level),
      },
      geometry: { type: 'Point', coordinates: [checkpoint.lon, checkpoint.lat] },
    })),
  );

  setData(map, CELL_SOURCE, analysis ? cellFeatures(analysis.heatmap) : []);
  setData(map, 'routes', lines);
  setData(map, 'checkpoints', points);
  if (bounds.isEmpty()) return;
  map.resize(); // the timeline has just appeared below the map
  // Leave room for the legend at the bottom.
  const bottom = Math.min(240, map.getContainer().clientHeight * 0.4);
  map.fitBounds(bounds, { padding: { top: 48, right: 48, bottom, left: 48 }, duration: 600 });
}

export function selectRoute(map: MapLibreMap, id: string): void {
  map.setFilter('route-other', isOther(id));
  map.setFilter('route-selected-casing', isSelected(id));
  map.setFilter('route-selected', isSelected(id));
  map.setFilter('checkpoints-other', isOther(id));
  map.setFilter('checkpoints', isSelected(id));
  map.setFilter('checkpoint-markers', isSelected(id));
}

function setData(map: MapLibreMap, source: string, features: Feature[]): void {
  map.getSource<GeoJSONSource>(source)?.setData({ type: 'FeatureCollection', features });
}
