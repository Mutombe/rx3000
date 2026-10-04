/**
 * A driver's line and their doors, on a map.
 *
 * ONE COMPONENT FOR BOTH VIEWS. The live rail and a driver's history ask the
 * same question of the same data — where did this van go and where did it
 * stop — so drawing it twice would be two maps that drift apart the first
 * time either is touched.
 *
 * NO KEY, AND THE SAME TILES THE ESTATE MAP LEARNED TO USE. See EstateMap in
 * HeadOffice: this drew from a provider that now wants an API key and every
 * tile came back stamped across its face. OpenStreetMap's own host needs
 * none, serves from one name, and this is well inside its fair use: a back
 * office map looked at by staff.
 *
 * THE LINE IS WHAT THE HANDSET DREW, not what a router thinks the road is.
 * Asking a routing service to draw it would answer a different question,
 * need the internet, and be wrong in exactly the case that matters, which is
 * a driver who went a different way.
 */
import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";

export interface Fix {
  lat: number;
  lng: number;
  at: string;
  accuracy_m: number | null;
}

export interface Drop {
  id: number;
  waybill_number: string;
  recipient: string;
  address: string;
  status: string;
  lat: number | null;
  lng: number | null;
}

/** Harare, until there is something to fit to. */
const HARARE: [number, number] = [-17.8252, 31.0335];

export default function RoundMap({
  path,
  drops,
  height = 320,
}: {
  path: Fix[];
  drops: Drop[];
  height?: number;
}) {
  const holder = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!holder.current || map.current) return;
    const m = L.map(holder.current, { zoomControl: true });
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright">' +
        "OpenStreetMap</a> contributors",
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    m.setView(HARARE, 11);
    return () => {
      m.remove();
      map.current = null;
      layer.current = null;
    };
  }, []);

  useEffect(() => {
    const group = layer.current;
    const m = map.current;
    if (!group || !m) return;
    group.clearLayers();

    const line: [number, number][] = path.map((p) => [p.lat, p.lng]);
    const touched: [number, number][] = [...line];

    if (line.length > 1) {
      // The wordmark's lighter navy. The red in the logo means stop in this
      // product and a route is not a warning; same rule the printed documents
      // and the apps follow. See backend services/brand.py.
      L.polyline(line, {
        color: "#12306b",
        weight: 4,
        opacity: 0.85,
        lineCap: "round",
        lineJoin: "round",
      }).addTo(group);
    }

    // Where they are NOW, which is the one thing somebody at a counter is
    // being asked. Drawn last of the line so it sits on top of it.
    const last = line[line.length - 1];
    if (last) {
      L.circleMarker(last, {
        radius: 9,
        color: "#ffffff",
        weight: 3,
        fillColor: "#12306b",
        fillOpacity: 1,
      })
        .addTo(group)
        .bindPopup(
          `Last seen ${new Date(path[path.length - 1]!.at).toLocaleTimeString()}`,
        );
    }

    for (const drop of drops) {
      if (drop.lat === null || drop.lng === null) continue;
      const done = drop.status === "delivered";
      L.circleMarker([drop.lat, drop.lng], {
        radius: 7,
        color: "#ffffff",
        weight: 2,
        // Green for handed over, the stop red for one that failed, and the
        // brand ink for one still out. Status colour, not brand colour.
        fillColor: done ? "#1f6b4f" : drop.status === "failed" ? "#9e3226" : "#032153",
        fillOpacity: 1,
      })
        .addTo(group)
        .bindPopup(
          `<b>${drop.waybill_number}</b><br>${drop.recipient || ""}<br>` +
            `${drop.address || ""}<br>${done ? "Delivered" : drop.status}`,
        );
      touched.push([drop.lat, drop.lng]);
    }

    if (touched.length > 1) {
      m.fitBounds(L.latLngBounds(touched), { padding: [28, 28], maxZoom: 16 });
    } else if (touched.length === 1) {
      m.setView(touched[0]!, 15);
    }
  }, [path, drops]);

  return (
    <div
      ref={holder}
      className="round-map"
      style={{ height }}
      aria-label="Where this round went"
    />
  );
}
