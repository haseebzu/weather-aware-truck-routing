import { create } from 'zustand';

/** The slider covers the hours 0 to 48 after departure. */
export const LAST_HOUR = 48;

interface OpenCheckpoint {
  routeId: string;
  index: number;
}

interface AppState {
  /** The route the user picked, or null to show the recommended one. */
  pickedRouteId: string | null;
  openCheckpoint: OpenCheckpoint | null;
  /** Hours after departure shown by the map's shading. */
  hour: number;
  pickRoute: (id: string) => void;
  showCheckpoint: (routeId: string, index: number) => void;
  closeCheckpoint: () => void;
  setHour: (hour: number) => void;
  reset: () => void;
}

/** What the user is looking at. Both the map and the panel read and change it. */
export const useAppStore = create<AppState>((set) => ({
  pickedRouteId: null,
  openCheckpoint: null,
  hour: 0,
  pickRoute: (id) => set({ pickedRouteId: id, openCheckpoint: null }),
  showCheckpoint: (routeId, index) =>
    set({ pickedRouteId: routeId, openCheckpoint: { routeId, index } }),
  closeCheckpoint: () => set({ openCheckpoint: null }),
  setHour: (hour) => set({ hour }),
  reset: () => set({ pickedRouteId: null, openCheckpoint: null, hour: 0 }),
}));
