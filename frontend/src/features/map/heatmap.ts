import type { Feature } from 'geojson';
import type { ExpressionSpecification, Map as MapLibreMap } from 'maplibre-gl';
import type { TripAnalysis } from '../../api/types';
import { LEVEL_ORDER, RISK_LEVELS, levelName } from '../../risk';
import { LAST_HOUR } from '../../store/useAppStore';

export const CELL_SOURCE = 'cells';

const CELL_OPACITY = 0.5;
/** Zoomed out, a cell is only a few pixels wide, so a wide outline keeps it visible. */
const EDGE_OPACITY: ExpressionSpecification = ['interpolate', ['linear'], ['zoom'], 6, 1, 7.5, 0];
const EDGE_WIDTH: ExpressionSpecification = ['interpolate', ['linear'], ['zoom'], 3, 16, 6, 14];

const cellLayer = (hour: number) => `heatmap-${hour}`;
const edgeLayer = (hour: number) => `heatmap-edge-${hour}`;

/**
 * Add the layers for every hour, all invisible. The hours share one set of cell shapes.
 *
 * A single layer with a changing colour expression looks simpler, but MapLibre rebuilds every cell
 * when a per-cell colour changes. Opacity is one number per layer, so changing it rebuilds nothing.
 */
export function addHeatmapLayers(map: MapLibreMap, beforeId: string | undefined): void {
  for (let hour = 0; hour <= LAST_HOUR; hour++) {
    const level: ExpressionSpecification = ['get', `h${hour}`];

    map.addLayer(
      {
        id: edgeLayer(hour),
        type: 'line',
        source: CELL_SOURCE,
        maxzoom: 7.5,
        layout: { 'line-join': 'round', 'line-sort-key': level }, // higher risk is drawn on top
        paint: {
          // Solid and pale: see-through edges would darken wherever neighbours overlap.
          'line-color': colorOf(level, lighten),
          'line-width': EDGE_WIDTH,
          'line-opacity': 0,
          'line-opacity-transition': { duration: 0 },
        },
      },
      beforeId,
    );
    map.addLayer(
      {
        id: cellLayer(hour),
        type: 'fill',
        source: CELL_SOURCE,
        paint: {
          'fill-color': colorOf(level),
          'fill-opacity': 0,
          'fill-opacity-transition': { duration: 0 },
          'fill-antialias': false, // no seams between neighbouring cells
        },
      },
      beforeId,
    );
  }
}

function colorOf(level: ExpressionSpecification, adjust = (color: string) => color) {
  const pairs = LEVEL_ORDER.flatMap((name, index) => [index, adjust(RISK_LEVELS[name].color)]);
  const fallback = RISK_LEVELS.UNKNOWN.color;
  return ['match', level, ...pairs, fallback] as unknown as ExpressionSpecification;
}

/** Mix a #rrggbb colour with 35% white. */
function lighten(color: string): string {
  const channels = [1, 3, 5].map((start) => parseInt(color.slice(start, start + 2), 16));
  return `rgb(${channels.map((value) => Math.round(value * 0.65 + 255 * 0.35)).join(',')})`;
}

export function showHeatmapHour(map: MapLibreMap, hour: number, previousHour: number | null): void {
  if (previousHour !== null) setOpacity(map, previousHour, 0, 0);
  setOpacity(map, hour, CELL_OPACITY, EDGE_OPACITY);
}

function setOpacity(
  map: MapLibreMap,
  hour: number,
  cell: number,
  edge: number | ExpressionSpecification,
): void {
  map.setPaintProperty(cellLayer(hour), 'fill-opacity', cell);
  map.setPaintProperty(edgeLayer(hour), 'line-opacity', edge);
}

/** Turn grid cells into squares with a level for each hour, as properties h0 to h48. */
export function cellFeatures({ cells, cell_size_deg }: TripAnalysis['heatmap']): Feature[] {
  const half = cell_size_deg / 2;
  return cells.map(({ lat, lon, levels }) => ({
    type: 'Feature',
    properties: Object.fromEntries(
      levels.map((level, hour) => [`h${hour}`, LEVEL_ORDER.indexOf(levelName(level))]),
    ),
    geometry: {
      type: 'Polygon',
      coordinates: [
        [
          [lon - half, lat - half],
          [lon + half, lat - half],
          [lon + half, lat + half],
          [lon - half, lat + half],
          [lon - half, lat - half],
        ],
      ],
    },
  }));
}
