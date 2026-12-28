"""The encoded polyline format, used by openrouteservice, OSRM and this app's own API."""

from collections.abc import Iterable


def decode(encoded: str) -> list[tuple[float, float]]:
    """Return (lat, lon) pairs. Each number is a delta, stored in 5-bit chunks."""
    numbers = []
    value = shift = 0
    for character in encoded:
        chunk = ord(character) - 63
        value |= (chunk & 0x1F) << shift
        shift += 5
        if chunk < 0x20:  # last chunk of this number; its lowest bit is the sign
            numbers.append(~(value >> 1) if value & 1 else value >> 1)
            value = shift = 0

    points = []
    lat = lon = 0
    for lat_change, lon_change in zip(numbers[::2], numbers[1::2], strict=True):
        lat += lat_change
        lon += lon_change
        points.append((lat / 1e5, lon / 1e5))
    return points


def encode(points: Iterable[tuple[float, float]]) -> str:
    """Encode (lat, lon) pairs, to 5 decimal places."""
    characters = []
    previous = (0, 0)
    for lat, lon in points:
        current = (round(lat * 1e5), round(lon * 1e5))
        for new, old in zip(current, previous, strict=True):
            change = new - old
            value = ~(change << 1) if change < 0 else change << 1
            while value >= 0x20:
                characters.append(chr((value & 0x1F | 0x20) + 63))
                value >>= 5
            characters.append(chr(value + 63))
        previous = current
    return "".join(characters)
