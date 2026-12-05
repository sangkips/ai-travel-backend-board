/**
 * A stand-in for `maplibre-gl` in component tests: jsdom has no WebGL, so the real map can't draw.
 * It keeps what the app uses: a map with a centre that tests can move (firing "moveend"), and markers
 * whose elements land in the page, so tests find pins by role and name like any other button. The
 * real map is covered by a browser test (e2e/).
 */
type Handler = (event: { originalEvent?: unknown; lngLat?: { lng: number; lat: number } }) => void;

export const maps: FakeMap[] = [];

export class FakeMap {
  center: { lng: number; lat: number };
  zoom: number;
  container: HTMLElement;
  private handlers = new Map<string, Handler[]>();

  constructor(options: { container: HTMLElement; center: [number, number]; zoom: number }) {
    this.container = options.container;
    this.center = { lng: options.center[0], lat: options.center[1] };
    this.zoom = options.zoom;
    maps.push(this);
  }

  on(event: string, handler: Handler) {
    this.handlers.set(event, [...(this.handlers.get(event) ?? []), handler]);
    return this;
  }

  off(event: string, handler: Handler) {
    this.handlers.set(
      event,
      (this.handlers.get(event) ?? []).filter((h) => h !== handler),
    );
    return this;
  }

  getCenter() {
    return this.center;
  }

  /** About 0.1 degrees each way: a visible area roughly 11 km from centre to edge. */
  getBounds() {
    const { lng, lat } = this.center;
    return {
      getNorthEast: () => ({ lng: lng + 0.1, lat: lat + 0.1 }),
      getSouthWest: () => ({ lng: lng - 0.1, lat: lat - 0.1 }),
    };
  }

  /** What a user's drag does: the centre changes, then "moveend" fires, carrying the gesture's event. */
  moveTo(lat: number, lng: number) {
    this.center = { lng, lat };
    for (const handler of this.handlers.get("moveend") ?? []) handler({ originalEvent: new MouseEvent("mouseup") });
  }

  /** What a user's click on the map does: "click" fires with where it landed. */
  clickAt(lat: number, lng: number) {
    for (const handler of this.handlers.get("click") ?? []) {
      handler({ originalEvent: new MouseEvent("click"), lngLat: { lng, lat } });
    }
  }

  /** What code moving the map does in MapLibre: "moveend" fires too, but without an originalEvent. */
  setCenter(center: [number, number]) {
    this.center = { lng: center[0], lat: center[1] };
    for (const handler of this.handlers.get("moveend") ?? []) handler({});
    return this;
  }

  remove() {
    maps.splice(maps.indexOf(this), 1);
  }
}

export class FakeMarker {
  element: HTMLElement;
  lngLat: [number, number] = [0, 0];

  constructor(options: { element: HTMLElement }) {
    this.element = options.element;
  }

  setLngLat(lngLat: [number, number]) {
    this.lngLat = lngLat;
    return this;
  }

  addTo(map: FakeMap) {
    map.container.appendChild(this.element);
    return this;
  }

  remove() {
    this.element.remove();
  }
}

/** No worker to point at in tests. */
export function setWorkerUrl() {}

// The names the app imports (maplibre-gl 6 has named exports only).
export { FakeMap as Map, FakeMarker as Marker };
