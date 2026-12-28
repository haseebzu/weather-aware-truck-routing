import type { LatLon } from '../../api/types';

/** Decode an encoded polyline. Each number is a change from the last, in 5-bit chunks. */
export function decodePolyline(encoded: string): LatLon[] {
  const points: LatLon[] = [];
  let position = 0;
  let lat = 0;
  let lon = 0;

  function nextNumber(): number {
    let value = 0;
    let shift = 0;
    let chunk: number;
    do {
      chunk = encoded.charCodeAt(position++) - 63;
      value |= (chunk & 0x1f) << shift;
      shift += 5;
    } while (chunk >= 0x20);
    return value & 1 ? ~(value >> 1) : value >> 1; // the lowest bit is the sign
  }

  while (position < encoded.length) {
    lat += nextNumber();
    lon += nextNumber();
    points.push([lat / 1e5, lon / 1e5]);
  }
  return points;
}
