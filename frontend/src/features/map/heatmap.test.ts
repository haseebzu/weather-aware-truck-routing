import type { Map as MapLibreMap } from 'maplibre-gl';
import { expect, test, vi } from 'vitest';
import { LEVEL_ORDER } from '../../risk';
import { cellFeatures, showHeatmapHour } from './heatmap';

const heatmap = (levels: (number | null)[]) => ({
  start_utc: '2026-12-30T14:00:00Z',
  cell_size_deg: 0.5,
  cells: [{ lat: 40, lon: -100, levels }],
  worst_levels: levels,
});

test('a cell is a closed square around its centre, with one property per hour', () => {
  const [cell] = cellFeatures(heatmap([0, 3, 4]));
  expect(cell.properties).toEqual({ h0: 0, h1: 3, h2: 4 });
  expect(cell.geometry).toEqual({
    type: 'Polygon',
    coordinates: [
      [
        [-100.25, 39.75],
        [-99.75, 39.75],
        [-99.75, 40.25],
        [-100.25, 40.25],
        [-100.25, 39.75],
      ],
    ],
  });
});

test('a missing hour is unknown, never Low', () => {
  const [cell] = cellFeatures(heatmap([null]));
  expect(LEVEL_ORDER[cell.properties!.h0]).toBe('UNKNOWN');
});

test('the API level numbers match the order used for colours', () => {
  expect(LEVEL_ORDER).toEqual(['LOW', 'MODERATE', 'HIGH', 'SEVERE', 'NO_TRAVEL', 'UNKNOWN']);
});

test('changing the hour only changes opacity', () => {
  const setPaintProperty = vi.fn();
  showHeatmapHour({ setPaintProperty } as unknown as MapLibreMap, 6, 5);
  expect(setPaintProperty.mock.calls).toEqual([
    ['heatmap-5', 'fill-opacity', 0],
    ['heatmap-edge-5', 'line-opacity', 0],
    ['heatmap-6', 'fill-opacity', 0.5],
    ['heatmap-edge-6', 'line-opacity', expect.anything()],
  ]);
});
