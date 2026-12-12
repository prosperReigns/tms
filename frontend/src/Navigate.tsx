import { useEffect, useMemo, useState, type FormEvent } from "react";
import { MapContainer, TileLayer, CircleMarker, Popup, Polyline, useMap } from "react-leaflet";
import { ArrowLeft, LocateFixed, Navigation, RefreshCw, Route as RouteIcon, AlertTriangle, Clock3, MapPin, ShieldCheck } from "lucide-react";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";
type Coordinate = { latitude: number; longitude: number };
type RouteSegment = { segment_id: string; name: string; area: string | null; latitude: number; longitude: number; speed_source: string; speed_kph: number; incidents: { title: string; type: string; severity: string; status: string }[] };
type PlannedRoute = { rank: number; estimated_minutes: number; distance_km: number; segment_count: number; measured_speed_segments: number; fallback_speed_segments: number; data_quality: string; segments: RouteSegment[]; warnings: string[] };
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
export default function Navigate() {
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [result, setResult] = useState<RouteResponse | null>(null);
  const [selected, setSelected] = useState(0);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [updated, setUpdated] = useState("");
  const originPoint = useMemo(() => parsePoint(origin), [origin]);
  const destinationPoint = useMemo(() => parsePoint(destination), [destination]);
  const route = result?.routes[selected] ?? null;
  const points = useMemo(() => route?.segments.map((item) => [item.latitude, item.longitude] as [number, number]) ?? [], [route]);
  async function locate() {
    setError("");
    if (!navigator.geolocation) { setError("Location is not supported by this browser. Enter coordinates instead."); return; }
    navigator.geolocation.getCurrentPosition(
      (position) => setOrigin(`${position.coords.latitude.toFixed(6)}, ${position.coords.longitude.toFixed(6)}`),
      () => setError("We couldn't access your location. Check browser permission or enter coordinates manually."),
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 },
    );
  }
  async function plan(event?: FormEvent) {
    event?.preventDefault();
    if (!originPoint || !destinationPoint) { setError("Enter valid latitude, longitude coordinates for both places."); return; }
    setBusy(true); setError("");
    try {
      const params = new URLSearchParams({
        origin_latitude: String(originPoint.latitude), origin_longitude: String(originPoint.longitude),
        destination_latitude: String(destinationPoint.latitude), destination_longitude: String(destinationPoint.longitude),
        alternatives: "3",
      });
      const response = await fetch(`${API}/api/v1/routes/plan?${params}`);
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `Route request failed (${response.status})`);
      setResult(body); setSelected(0); setUpdated(new Date().toLocaleTimeString());
    } catch (err) { setResult(null); setError(err instanceof Error ? err.message : "Unable to calculate this route."); }
    finally { setBusy(false); }
  }
  return <div className="navigate-shell">
    <header className="navigate-header">
      <a href="/" className="navigate-back"><ArrowLeft size={17}/> UrbanFlow</a>
      <div className="navigate-brand"><span><Navigation size={18}/></span><div><b>Navigate</b><small>COMMUTER ROUTE PLANNER</small></div></div>
      <span className="navigate-private"><ShieldCheck size={14}/> Location stays on this device</span>
    </header>
    <main className="navigate-main">
      <section className="navigate-intro"><div className="navigate-kicker">MOVE SMARTER AROUND LAGOS</div><h1>Where are you heading?</h1><p>Compare available routes using the road network and traffic information currently configured in UrbanFlow.</p></section>
      <div className="navigate-layout">
        <section className="navigate-panel">
          <form onSubmit={plan}>
            <label className="navigate-label"><MapPin size={15}/> Starting point</label>
            <input value={origin} onChange={(e) => setOrigin(e.target.value)} placeholder="Latitude, longitude (e.g. 6.5244, 3.3792)" aria-label="Starting point coordinates"/>
            <button type="button" className="navigate-location" onClick={locate}><LocateFixed size={15}/> Use my current location</button>
            <label className="navigate-label destination-label"><Navigation size={15}/> Destination</label>
            <input value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="Latitude, longitude" aria-label="Destination coordinates"/>
            <button className="navigate-submit" disabled={busy}>{busy ? <><RefreshCw className="spin" size={16}/> Finding routes…</> : <><RouteIcon size={17}/> Find routes</>}</button>
          </form>
          <p className="navigate-coordinate-help">Coordinates are used for this pilot. Place-name search and turn-by-turn guidance are not available yet.</p>
          {error && <div className="navigate-error"><AlertTriangle size={16}/>{error}</div>}
          {result && <div className="navigate-results">
            <div className="navigate-results-head"><div><b>{result.routes.length} route option{result.routes.length===1?"":"s"}</b><small>Updated {updated}</small></div><button onClick={() => void plan()} disabled={busy} aria-label="Refresh route"><RefreshCw size={16}/></button></div>
            {result.routes.map((item, index) => <button key={item.rank} className={`navigate-route-option ${selected===index?"selected":""}`} onClick={() => setSelected(index)}>
              <div className="route-option-top"><b>{index===0?"Fastest available":`Alternative ${index}`}</b><strong>{item.estimated_minutes} min</strong></div>
              <div className="route-option-meta">{item.distance_km} km <span>·</span> {item.segment_count} road sections</div>
              <div className="route-quality">{item.measured_speed_segments} measured · {item.fallback_speed_segments} calibrated estimates</div>
            </button>)}
            {route && <div className="navigate-detail">
              <b>Route conditions</b>
              {route.warnings.length ? route.warnings.map((warning, i) => <p className="route-warning" key={i}><AlertTriangle size={14}/>{warning}</p>) : <p className="route-clear">No active incident warnings are linked to these road sections.</p>}
              <div className="route-segment-list">{route.segments.map((segment) => <div key={segment.segment_id}><span>{segment.name}{segment.area ? ` · ${segment.area}` : ""}</span><small>{segment.speed_kph} km/h · {segment.speed_source === "measured" ? "measured" : "calibrated estimate"}</small></div>)}</div>
            </div>}
          </div>}
        </section>
        <section className="navigate-map-panel">
          <div className="navigate-map-heading"><div><b>Route map</b><small>{route ? "Selected route through mapped road segments" : "Map preview"}</small></div><span>LAGOS, NIGERIA</span></div>
          <div className="navigate-map"><MapContainer center={[6.5244,3.3792]} zoom={11} scrollWheelZoom>
            <TileLayer attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"/>
            {points.length>0 && <><FitRoute points={points}/><Polyline positions={points} pathOptions={{color:"#138b68",weight:6,opacity:.9}}/>{points.map((point,index)=><CircleMarker key={index} center={point} radius={index===0||index===points.length-1?8:5} pathOptions={{color:"#fff",weight:2,fillColor:"#138b68",fillOpacity:1}}><Popup>{route?.segments[index]?.name}</Popup></CircleMarker>)}</>}
          </MapContainer>{!route && <div className="navigate-map-empty"><RouteIcon size={24}/><b>Your route will appear here</b><span>Enter coordinates to see available road connections.</span></div>}</div>
          <div className="navigate-map-foot"><span><i className="route-legend-line"/> Selected route</span><span><i className="route-legend-dot"/> Mapped road point</span></div>
        </section>
      </div>
      <footer className="navigate-disclaimer"><AlertTriangle size={16}/><div><b>Pilot service — estimates may be incomplete.</b><p>Routes depend on the operator-configured road graph. Fresh measured speeds are preferred; otherwise, configured free-flow reference speeds may be used. Incident reports are warnings, not verified road conditions. This is not turn-by-turn navigation or a guaranteed live ETA.</p></div></footer>
    </main>
  </div>;
}
