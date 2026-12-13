import { useCallback, useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { MapContainer, TileLayer, CircleMarker, Popup, Polyline, useMap } from "react-leaflet";
import { ArrowLeft, LocateFixed, Navigation, RefreshCw, Route as RouteIcon, AlertTriangle, MapPin, ShieldCheck, Search, Clock3, CheckCircle2, Radio } from "lucide-react";

const API = import.meta.env.VITE_API_URL ?? "http://localhost:8000";
const GEOCODER = "https://photon.komoot.io/api/";
type Coordinate = { latitude: number; longitude: number };
type Place = { label: string; coordinate: Coordinate; detail: string };
type RouteSegment = { segment_id: string; name: string; area: string | null; latitude: number; longitude: number; geometry: [number, number][] | null; geometry_source: string; speed_source: string; speed_kph: number; incidents: { title: string; type: string; severity: string; status: string }[] };
type Maneuver = { type: string; instruction: string; turn_angle_degrees: number; from_segment_id: string; to_segment_id: string; junction: Coordinate; distance_from_route_start_km: number; geometry_gap_m: number };
type PlannedRoute = { maneuvers: Maneuver[]; rank: number; estimated_minutes: number; distance_km: number; segment_count: number; measured_speed_segments: number; fallback_speed_segments: number; data_quality: string; segments: RouteSegment[]; warnings: string[] };
type RouteResponse = { generated_at: string; routes: PlannedRoute[]; routing_method: string; limitations: string[] };
function FitRoute({ points }: { points: [number, number][] }) {
  const map = useMap();
  useEffect(() => { if (points.length > 1) map.fitBounds(points, { padding: [36, 36] }); }, [map, points]);
  return null;
}
function parsePoint(value: string): Coordinate | null {
  const parts = value.split(",").map((part) => Number(part.trim()));
  if (parts.length !== 2 || !parts.every(Number.isFinite) || Math.abs(parts[0]) > 90 || Math.abs(parts[1]) > 180) return null;
  return { latitude: parts[0], longitude: parts[1] };
}
function usePlaceSearch(query: string) {
  const [places, setPlaces] = useState<Place[]>([]);
  const [searching, setSearching] = useState(false);
  useEffect(() => {
    const text = query.trim();
    if (text.length < 3 || parsePoint(text)) { setPlaces([]); setSearching(false); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setSearching(true);
      try {
        const params = new URLSearchParams({ q: text, lat: "6.5244", lon: "3.3792", limit: "6", lang: "en" });
        const response = await fetch(`${GEOCODER}?${params}`, { signal: controller.signal, headers: { Accept: "application/geo+json" } });
        if (!response.ok) throw new Error("Place search unavailable");
        const data = await response.json();
        const found: Place[] = (data.features || []).map((feature: any) => {
          const p = feature.properties || {};
          const [longitude, latitude] = feature.geometry.coordinates;
          const label = [p.name, p.street, p.city || p.district || p.county, p.state].filter((v, i, a) => v && a.indexOf(v) === i).join(", ");
          return { label: label || "Unnamed place", detail: [p.type, p.country].filter(Boolean).join(" · "), coordinate: { latitude, longitude } };
        }).filter((place: Place) => Number.isFinite(place.coordinate.latitude) && Number.isFinite(place.coordinate.longitude));
        setPlaces(found);
      } catch (error) {
        if (!(error instanceof DOMException && error.name === "AbortError")) setPlaces([]);
      } finally { if (!controller.signal.aborted) setSearching(false); }
    }, 450);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query]);
  return { places, searching };
}
function PlaceInput({ label, value, onChange, onSelect, icon }: { label: string; value: string; onChange: (v: string) => void; onSelect: (place: Place) => void; icon: ReactNode }) {
  const { places, searching } = usePlaceSearch(value);
  const [open, setOpen] = useState(false);
  return <div className="navigate-place-wrap">
    <label className="navigate-label">{icon}{label}</label>
    <div className="navigate-place-input"><input value={value} onChange={(e) => { onChange(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onBlur={() => window.setTimeout(() => setOpen(false), 160)} placeholder="Search a Lagos place or enter lat, lon" aria-label={label} autoComplete="off"/>{searching && <RefreshCw size={14} className="navigate-search-spin"/>}</div>
    {open && places.length > 0 && <div className="navigate-suggestions" role="listbox">{places.map((place, index) => <button type="button" key={`${place.label}-${index}`} onMouseDown={(e) => e.preventDefault()} onClick={() => { onSelect(place); setOpen(false); }}><MapPin size={14}/><span><b>{place.label}</b><small>{place.detail}</small></span></button>)}</div>}
  </div>;
}
export default function Navigate() {
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [originPlace, setOriginPlace] = useState<Coordinate | null>(null);
  const [destinationPlace, setDestinationPlace] = useState<Coordinate | null>(null);
  const [result, setResult] = useState<RouteResponse | null>(null);
  const [selected, setSelected] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [updated, setUpdated] = useState("");
  const [autoRefresh, setAutoRefresh] = useState(true);
  const [routeNotice, setRouteNotice] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const originPoint = useMemo(() => parsePoint(origin) || originPlace, [origin, originPlace]);
  const destinationPoint = useMemo(() => parsePoint(destination) || destinationPlace, [destination, destinationPlace]);
  const route = result?.routes[selected] ?? null;
  const points = useMemo(() => route?.segments.flatMap((item) => item.geometry?.length ? item.geometry : [[item.latitude, item.longitude] as [number, number]]) ?? [], [route]);
  const requestRoute = useCallback(async (silent = false) => {
    if (!originPoint || !destinationPoint) {
      if (!silent) setError("Choose a starting point and destination from the place suggestions, or enter valid coordinates.");
      return;
    }
    if (silent) setRefreshing(true); else setBusy(true);
    if (!silent) setError("");
    try {
      const params = new URLSearchParams({
        origin_latitude: String(originPoint.latitude), origin_longitude: String(originPoint.longitude),
        destination_latitude: String(destinationPoint.latitude), destination_longitude: String(destinationPoint.longitude),
        alternatives: "3",
      });
      const response = await fetch(`${API}/api/v1/routes/plan?${params}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `Route request failed (${response.status})`);
      const next = body as RouteResponse;
      const previous = result?.routes[selected];
      const previousKey = previous?.segments.map((segment) => segment.segment_id).join("|");
      const sameIndex = previousKey ? next.routes.findIndex((candidate) => candidate.segments.map((segment) => segment.segment_id).join("|") === previousKey) : -1;
      const chosenIndex = sameIndex >= 0 ? sameIndex : 0;
      const chosen = next.routes[chosenIndex];
      if (silent && previous && chosen) {
        const delta = chosen.estimated_minutes - previous.estimated_minutes;
        const pathChanged = previousKey !== chosen.segments.map((segment) => segment.segment_id).join("|");
        if (pathChanged) setRouteNotice("Traffic or road conditions changed the recommended route. Review the updated route before continuing.");
        else if (delta !== 0) setRouteNotice(`Updated journey estimate: ${delta > 0 ? "+" : ""}${delta} minute${Math.abs(delta) === 1 ? "" : "s"} since the last check.`);
        else setRouteNotice("Route checked. No change to the selected route or estimated time.");
      } else if (!silent) setRouteNotice("");
      setResult(next); setSelected(chosenIndex); setUpdated(new Date().toLocaleTimeString());
    } catch (err) {
      if (!silent) { setResult(null); setError(err instanceof Error ? err.message : "Unable to calculate this route."); }
      else setRouteNotice("Automatic update could not reach the routing service. Your last route is still displayed.");
    } finally { setBusy(false); setRefreshing(false); }
  }, [originPoint, destinationPoint, result, selected]);
  function plan(event?: FormEvent) { event?.preventDefault(); void requestRoute(false); }
  function chooseOrigin(place: Place) { setOrigin(place.label); setOriginPlace(place.coordinate); }
  function chooseDestination(place: Place) { setDestination(place.label); setDestinationPlace(place.coordinate); }
  function locate() {
    setError("");
    if (!navigator.geolocation) { setError("Location is not supported by this browser. Search for a place or enter coordinates."); return; }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const point = { latitude: position.coords.latitude, longitude: position.coords.longitude };
        setOrigin(`${point.latitude.toFixed(6)}, ${point.longitude.toFixed(6)}`); setOriginPlace(point);
      },
      () => setError("We couldn't access your location. Check browser permission or enter a starting point manually."),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 },
    );
  }
  useEffect(() => {
    if (!autoRefresh || !result) return;
    const timer = window.setInterval(() => { void requestRoute(true); }, 60000);
    return () => window.clearInterval(timer);
  }, [autoRefresh, result, requestRoute]);
  return <div className="navigate-shell">
    <header className="navigate-header">
      <a href="/" className="navigate-back"><ArrowLeft size={17}/> UrbanFlow</a>
      <div className="navigate-brand"><span><Navigation size={18}/></span><div><b>Navigate</b><small>COMMUTER ROUTE PLANNER</small></div></div>
      <span className="navigate-private"><ShieldCheck size={14}/> Location is not saved</span>
    </header>
    <main className="navigate-main">
      <section className="navigate-intro"><div className="navigate-kicker">MOVE SMARTER AROUND LAGOS</div><h1>Where are you heading?</h1><p>Search for places around Lagos, compare available routes and keep an eye on changing traffic information.</p></section>
      <div className="navigate-layout">
        <section className="navigate-panel">
          <form onSubmit={plan}>
            <PlaceInput label="Starting point" value={origin} onChange={(value) => { setOrigin(value); setOriginPlace(null); }} onSelect={chooseOrigin} icon={<MapPin size={15}/>} />
            <button type="button" className="navigate-location" onClick={locate}><LocateFixed size={15}/> Use my current location</button>
            <PlaceInput label="Destination" value={destination} onChange={(value) => { setDestination(value); setDestinationPlace(null); }} onSelect={chooseDestination} icon={<Navigation size={15}/>} />
            <button className="navigate-submit" disabled={busy}>{busy ? <><RefreshCw className="spin" size={16}/> Finding routes…</> : <><RouteIcon size={17}/> Find routes</>}</button>
          </form>
          <p className="navigate-coordinate-help">Place suggestions are provided by OpenStreetMap-based Photon. Your search text is sent to that service. Device location is requested only when you tap the location button.</p>
          {error && <div className="navigate-error"><AlertTriangle size={16}/>{error}</div>}
          {result && <div className="navigate-results">
            <div className="navigate-results-head"><div><b>{result.routes.length} route option{result.routes.length===1?"":"s"}</b><small>Updated {updated}</small></div><button onClick={() => void requestRoute(true)} disabled={refreshing} aria-label="Refresh route"><RefreshCw size={16}/></button></div>
            <label className="navigate-auto-refresh"><input type="checkbox" checked={autoRefresh} onChange={(e) => setAutoRefresh(e.target.checked)}/><Radio size={14}/> Refresh traffic and routes every minute</label>
            {routeNotice && <div className="navigate-route-notice"><CheckCircle2 size={15}/>{routeNotice}</div>}
            {result.routes.map((item, index) => <button key={item.rank} className={`navigate-route-option ${selected===index?"selected":""}`} onClick={() => { setSelected(index); setRouteNotice(""); }}>
              <div className="route-option-top"><b>{index===0?"Fastest available":`Alternative ${index}`}</b><strong>{item.estimated_minutes} min</strong></div>
              <div className="route-option-meta">{item.distance_km} km <span>·</span> {item.segment_count} road sections</div>
              <div className="route-quality">{item.measured_speed_segments} measured · {item.fallback_speed_segments} calibrated estimates</div>
            </button>)}
            {route && <div className="navigate-detail">
              <b>Route conditions</b>
              {route.warnings.length ? route.warnings.map((warning, i) => <p className="route-warning" key={i}><AlertTriangle size={14}/>{warning}</p>) : <p className="route-clear">No active incident warnings are linked to these road sections.</p>}
              {route.maneuvers?.length > 0 && <div className="route-maneuvers"><b>Geometry-backed junction guidance</b>{route.maneuvers.map((m, i) => <p key={`${m.from_segment_id}-${m.to_segment_id}-${i}`}><Navigation size={13}/><span>{m.instruction}<small>{m.distance_from_route_start_km} km from route start · {m.geometry_gap_m} m centreline gap</small></span></p>)}</div>}
              <div className="route-segment-list">{route.segments.map((segment) => <div key={segment.segment_id}><span>{segment.name}{segment.area ? ` · ${segment.area}` : ""}</span><small>{segment.speed_kph} km/h · {segment.speed_source === "measured" ? "measured" : "calibrated estimate"}</small></div>)}</div>
            </div>}
          </div>}
        </section>
        <section className="navigate-map-panel">
          <div className="navigate-map-heading"><div><b>Route map</b><small>{route ? "Selected route through mapped road segments" : "Map preview"}</small></div><span>LAGOS, NIGERIA</span></div>
          <div className="navigate-map"><MapContainer center={[6.5244,3.3792]} zoom={11} scrollWheelZoom>
            <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/>
            {points.length>0 && <><FitRoute points={points}/><Polyline positions={points} pathOptions={{color:"#138b68",weight:6,opacity:.9}}/>{points.map((point,index)=><CircleMarker key={index} center={point} radius={index===0||index===points.length-1?8:5} pathOptions={{color:"#fff",weight:2,fillColor:"#138b68",fillOpacity:1}}><Popup>{route?.segments[index]?.name}</Popup></CircleMarker>)}</>}
          </MapContainer>{!route && <div className="navigate-map-empty"><RouteIcon size={24}/><b>Your route will appear here</b><span>Search for a starting point and destination to see available road connections.</span></div>}</div>
          <div className="navigate-map-foot"><span><i className="route-legend-line"/> Selected route</span><span><i className="route-legend-dot"/> Mapped road point</span></div>
        </section>
      </div>
      <footer className="navigate-disclaimer"><AlertTriangle size={16}/><div><b>Pilot service — estimates may be incomplete.</b><p>Routes depend on the operator-configured road graph. Fresh measured speeds are preferred; otherwise, configured free-flow reference speeds may be used. Automatic refresh checks the same route every minute; it cannot create traffic data where sensors are not deployed. Incident reports are warnings, not verified conditions. This is not turn-by-turn navigation or a guaranteed live ETA.</p></div></footer>
    </main>
  </div>;
}
