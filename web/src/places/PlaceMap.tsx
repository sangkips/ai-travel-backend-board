import { Map as MapLibreMap, Marker, setWorkerUrl } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// MapLibre draws tiles in a web worker shipped as its own file: Vite serves it, and this says where.
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { useEffect, useRef } from "react";
import type { SafetyLabel } from "@/gql/graphql";
import { distanceKm, type LatLng } from "./geo";
import { SAFETY_LABEL_TEXT } from "./labels";

setWorkerUrl(workerUrl);

// OpenStreetMap tiles from OpenFreeMap: no account or API key (web/PLAN.md).
const STYLE = "https://tiles.openfreemap.org/styles/liberty";

const PIN_COLOUR: Record<SafetyLabel, string> = {
  SAFE: "bg-emerald-600",
  CAUTION: "bg-amber-500",
  AVOID: "bg-red-600",
  UNRATED: "bg-slate-400",
};

export interface Pin {
  id: string;
  name: string;
  lat: number;
  lng: number;
  safetyLabel: SafetyLabel;
}

/** What's in view: its centre, and the distance from there to a corner (a search radius covering it). */
export interface View extends LatLng {
  radiusKm: number;
  /** The user moved the map (a gesture), rather than the page. */
  byUser: boolean;
}

/**
 * The map, with a pin per Place coloured by its Safety Label. It moves to `center` when that changes
 * (the start: Nairobi, or the user's location), and reports what's in view after every move.
 */
export function PlaceMap(props: {
  center: LatLng;
  pins: Pin[];
  onSelect(id: string): void;
  onMove(view: View): void;
  /** Clicking the map picks a point (adding a Place); `picked` shows it as a pin. */
  onPick?(point: LatLng): void;
  picked?: LatLng | null;
  /** A Boundary being drawn: its corners, in order, each shown as a numbered pin. */
  corners?: LatLng[];
}) {
  const container = useRef<HTMLDivElement>(null);
  const map = useRef<MapLibreMap | null>(null);
  const { onSelect, onMove, onPick } = props;

  useEffect(() => {
    if (!container.current) return;
    const created = new MapLibreMap({
      container: container.current,
      style: STYLE,
      center: [props.center.lng, props.center.lat],
      zoom: 12,
    });
    map.current = created;
    // MapLibre fires "moveend" for moves made by code too; only a gesture's carries its originalEvent.
    const reportView = (event: { originalEvent?: unknown }) => {
      const center = created.getCenter();
      const corner = created.getBounds().getNorthEast();
      onMove({
        lat: center.lat,
        lng: center.lng,
        radiusKm: distanceKm(center, corner),
        byUser: Boolean(event.originalEvent),
      });
    };
    created.on("moveend", reportView);
    return () => {
      created.off("moveend", reportView);
      created.remove();
      map.current = null;
    };
    // Created once; later centre changes come from the user moving it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const { lat, lng } = props.center;
  useEffect(() => {
    map.current?.setCenter([lng, lat]);
  }, [lat, lng]);

  useEffect(() => {
    const current = map.current;
    if (!current) return;
    const markers = props.pins.map((pin) => {
      const element = document.createElement("button");
      element.type = "button";
      element.setAttribute("aria-label", `${pin.name}, ${SAFETY_LABEL_TEXT[pin.safetyLabel]}`);
      element.className = `h-4 w-4 rounded-full border-2 border-white shadow ${PIN_COLOUR[pin.safetyLabel]}`;
      element.addEventListener("click", () => onSelect(pin.id));
      return new Marker({ element }).setLngLat([pin.lng, pin.lat]).addTo(current);
    });
    return () => markers.forEach((marker) => marker.remove());
  }, [props.pins, onSelect]);

  useEffect(() => {
    const current = map.current;
    if (!current || !onPick) return;
    const pick = (event: { lngLat: { lat: number; lng: number } }) =>
      onPick({ lat: event.lngLat.lat, lng: event.lngLat.lng });
    current.on("click", pick);
    return () => {
      current.off("click", pick);
    };
  }, [onPick]);

  const picked = props.picked;
  useEffect(() => {
    const current = map.current;
    if (!current || !picked) return;
    const element = document.createElement("div");
    element.setAttribute("role", "img");
    element.setAttribute("aria-label", "New Place pin");
    element.className = "h-5 w-5 rounded-full border-2 border-white bg-indigo-600 shadow";
    const marker = new Marker({ element }).setLngLat([picked.lng, picked.lat]).addTo(current);
    return () => {
      marker.remove();
    };
  }, [picked]);

  const corners = props.corners;
  useEffect(() => {
    const current = map.current;
    if (!current || !corners) return;
    const markers = corners.map((corner, i) => {
      const element = document.createElement("div");
      element.setAttribute("role", "img");
      element.setAttribute("aria-label", `Corner ${i + 1}`);
      element.textContent = String(i + 1);
      // A click on a corner isn't a click on the map: it would add another corner on top of this one.
      element.addEventListener("click", (event) => event.stopPropagation());
      element.className =
        "flex h-5 w-5 items-center justify-center rounded-full border-2 border-white bg-indigo-600 text-[10px] text-white shadow";
      return new Marker({ element }).setLngLat([corner.lng, corner.lat]).addTo(current);
    });
    return () => markers.forEach((marker) => marker.remove());
  }, [corners]);

  return <div ref={container} role="region" aria-label="Map of Places" className="h-[60vh] w-full rounded border" />;
}
