/**
 * A map, with no API key and no CDN.
 *
 * WHY A WEBVIEW AND NOT react-native-maps
 *
 * react-native-maps is Google Maps on Android, and Google Maps wants a key,
 * a billing account and a quota. Every other map in this product is Leaflet
 * over OpenStreetMap tiles, which wants none of those: `HeadOffice.tsx`
 * already draws branch pins that way. One mapping stack across the product,
 * and nothing to expire at two in the morning.
 *
 * WHY LEAFLET IS BUNDLED
 *
 * See vendor/leaflet.ts. A map library fetched at runtime is a blank
 * rectangle on exactly the connection this product is used on. Bundled, a
 * driver with no bars still gets the map furniture and the line they drove;
 * only the tiles are missing, and a route drawn over an empty grid is still a
 * route.
 *
 * WHAT IT DRAWS
 *
 * A path, and pins. Deliberately not a routing service: the line here is the
 * one the handset actually drew, which is what was driven. Asking a router
 * how far it would have been answers a different question and needs the
 * internet.
 */
import React, { useMemo } from "react";
import { View } from "react-native";
import { WebView } from "react-native-webview";

import { LEAFLET_CSS, LEAFLET_JS } from "../vendor/leaflet";
import { radius } from "./theme";

export type Point = { lat: number; lng: number };
export type Pin = Point & { label?: string; kind?: "drop" | "done" | "shop" };

/** Harare, for a map with nothing on it yet to open somewhere sensible. */
const HARARE: Point = { lat: -17.8252, lng: 31.0335 };

export function Map({
  path = [],
  pins = [],
  height = 280,
}: {
  path?: Point[];
  pins?: Pin[];
  height?: number;
}) {
  const html = useMemo(() => {
    const centre = path[0] ?? pins[0] ?? HARARE;
    return `<!doctype html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<style>${LEAFLET_CSS}
html,body,#map{margin:0;padding:0;height:100%;width:100%;background:#f2f4f9}
.pin{border-radius:50%;border:2px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.4)}
</style></head><body><div id="map"></div>
<script>${LEAFLET_JS}</script>
<script>
var map = L.map('map', { attributionControl: false, zoomControl: false })
  .setView([${centre.lat}, ${centre.lng}], 13);
L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
  { maxZoom: 19 }).addTo(map);

var path = ${JSON.stringify(path.map((p) => [p.lat, p.lng]))};
var pins = ${JSON.stringify(pins)};
var touched = [];

if (path.length > 1) {
  // #12306b is the lighter navy of the wordmark. See theme.ts: the red in
  // the logo is not used in the interface, so a route is navy.
  var line = L.polyline(path, { color: '#12306b', weight: 4, opacity: .9,
                                lineCap: 'round', lineJoin: 'round' });
  line.addTo(map);
  touched = touched.concat(path);
}

function dot(colour) {
  return L.divIcon({ className: '', iconSize: [14, 14], iconAnchor: [7, 7],
    html: '<div class="pin" style="width:14px;height:14px;background:' +
          colour + '"></div>' });
}
pins.forEach(function (p) {
  var colour = p.kind === 'done' ? '#1f6b4f'
             : p.kind === 'shop' ? '#032153' : '#9e3226';
  var m = L.marker([p.lat, p.lng], { icon: dot(colour) }).addTo(map);
  if (p.label) m.bindPopup(p.label);
  touched.push([p.lat, p.lng]);
});

if (touched.length > 1) {
  map.fitBounds(L.latLngBounds(touched), { padding: [28, 28], maxZoom: 16 });
} else if (touched.length === 1) {
  map.setView(touched[0], 15);
}
</script></body></html>`;
  }, [path, pins]);

  return (
    <View
      style={{
        height,
        borderRadius: radius.card,
        overflow: "hidden",
        backgroundColor: "#f2f4f9",
      }}
    >
      <WebView
        originWhitelist={["*"]}
        source={{ html }}
        style={{ flex: 1, backgroundColor: "transparent" }}
        // Nothing here navigates. A map that can be browsed away from is a
        // way into a WebView with no address bar and no way back.
        onShouldStartLoadWithRequest={(r) => r.url === "about:blank"}
        scrollEnabled={false}
        javaScriptEnabled
      />
    </View>
  );
}
