import { useCallback, useEffect, useMemo, useState } from "react";
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from "react-leaflet";
import { Activity, AlertTriangle, ArrowDownRight, ArrowUpRight, CarFront, Clock3, Layers3, MapPin, Radio, RefreshCw, Search, ShieldCheck, Signal, TrafficCone } from "lucide-react";

const API = import.meta.env.VITE_API_URL || "http://localhost:8000";

type Condition = "free_flow" | "moderate" | "heavy" | "severe" | "unknown";
type TrafficSegment = {
  segment_id: string;
  segment_name: string;
  area: string | null;
  condition: Condition;
  average_speed_kph: number | null;
  vehicle_count: number;
  observed_at: string;
};
type Summary = {
  monitored_segments: number;
  conditions: Record<Condition, number>;
  segments: TrafficSegment[];
};
type GeoFeature = {
  type: "Feature";
  geometry: { type: string; coordinates: number[] };
  properties: { id: string; name: string; area: string | null };
};
type GeoCollection = { type: "FeatureCollection"; features: GeoFeature[] };

const emptySummary: Summary = {
  monitored_segments: 0,
  conditions: { free_flow: 0, moderate: 0, heavy: 0, severe: 0, unknown: 0 },
  segments: [],
};

const conditionLabels: Record<Condition, string> = {
  free_flow: "Free flow",
  moderate: "Moderate",
  heavy: "Heavy",
  severe: "Severe",
  unknown: "No data",
};

function formatTime(value?: string) {
  if (!value) return "No recent update";
  return new Intl.DateTimeFormat("en-NG", { hour: "2-digit", minute: "2-digit", day: "2-digit", month: "short" }).format(new Date(value));
}

function FitLagos() {
  const map = useMap();
  useEffect(() => { map.setView([6.5244, 3.3792], 11); }, [map]);
  return null;
}

function TrafficMap({ geo, segments }: { geo: GeoCollection; segments: TrafficSegment[] }) {
  const statusById = useMemo(() => new Map(segments.map((s) => [s.segment_id, s])), [segments]);
  const colors: Record<Condition, string> = {
    free_flow: "#16a879", moderate: "#e3a52f", heavy: "#ef783e", severe: "#e34f5f", unknown: "#8a98a9",
  };
  return (
    <MapContainer center={[6.5244, 3.3792]} zoom={11} scrollWheelZoom className="traffic-map">
      <FitLagos />
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      {geo.features.map((feature) => {
        const [lng, lat] = feature.geometry.coordinates;
        const item = statusById.get(feature.properties.id);
        const condition = item?.condition ?? "unknown";
        return (
          <CircleMarker key={feature.properties.id} center={[lat, lng]} radius={9}
            pathOptions={{ color: colors[condition], fillColor: colors[condition], fillOpacity: 0.88, weight: 2 }}>
            <Popup>
              <strong>{feature.properties.name}</strong><br />
              {feature.properties.area || "Lagos"}<br />
              {conditionLabels[condition]}{item?.average_speed_kph != null ? ` · ${item.average_speed_kph} km/h` : ""}
            </Popup>
          </CircleMarker>
        );
      })}
    </MapContainer>
  );
}

function App() {
  const [summary, setSummary] = useState<Summary>(emptySummary);
  const [geo, setGeo] = useState<GeoCollection>({ type: "FeatureCollection", features: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState<"all" | Condition>("all");
  const [lastUpdated, setLastUpdated] = useState<Date | null>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const [summaryResponse, mapResponse] = await Promise.all([
        fetch(`${API}/api/v1/traffic/summary`),
        fetch(`${API}/api/v1/segments/map`),
      ]);
      if (!summaryResponse.ok || !mapResponse.ok) throw new Error("The UrbanFlow API did not return a successful response.");
      const [summaryData, mapData] = await Promise.all([summaryResponse.json(), mapResponse.json()]);
      setSummary(summaryData);
      setGeo(mapData);
      setLastUpdated(new Date());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to connect to the UrbanFlow API.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), 30000);
    return () => window.clearInterval(timer);
  }, [load]);

  const filtered = useMemo(() => summary.segments.filter((segment) => {
    const matchesQuery = `${segment.segment_name} ${segment.area || ""}`.toLowerCase().includes(query.toLowerCase());
    return matchesQuery && (filter === "all" || segment.condition === filter);
  }), [summary.segments, query, filter]);

  const updatedLabel = lastUpdated ? lastUpdated.toLocaleTimeString("en-NG", { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "Waiting for API";

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-mark"><TrafficCone size={22} /></div><div><b>urbanflow</b><span>TRAFFIC INTELLIGENCE</span></div></div>
        <div className="nav-caption">WORKSPACE</div>
        <div className="nav-item active"><Layers3 size={18} /> Command overview</div>
        <div className="nav-item"><MapPin size={18} /> Road network</div>
        <div className="nav-item"><Activity size={18} /> Traffic analytics</div>
        <div className="nav-item"><AlertTriangle size={18} /> Incidents <span className="nav-soon">NEXT</span></div>
        <div className="sidebar-bottom"><div className="connection"><span className={error ? "dot offline" : "dot"} />{error ? "API disconnected" : "API connection"}</div><small>URBANFLOW MVP · LAGOS</small></div>
      </aside>

      <main className="main-content">
        <header className="topbar">
          <div><div className="eyebrow">LAGOS STATE / COMMAND CENTRE</div><h1>Traffic overview</h1></div>
          <div className="top-actions"><div className="live-indicator"><span /> LIVE MONITORING</div><button className="refresh-button" onClick={() => void load()} disabled={loading}><RefreshCw size={15} className={loading ? "spin" : ""} /> Refresh</button></div>
        </header>

        {error && <div className="error-banner"><AlertTriangle size={17} /><div><b>Unable to load live traffic data</b><span>{error} Check that the API and database are running.</span></div><button onClick={() => void load()}>Retry</button></div>}

        <section className="stat-grid">
          <article className="stat-card"><div className="stat-top"><span>MONITORED ROAD SEGMENTS</span><MapPin size={17} /></div><div className="stat-value">{summary.monitored_segments}</div><div className="stat-foot"><span className="neutral-tag">Registered in system</span></div></article>
          <article className="stat-card"><div className="stat-top"><span>HEAVY / SEVERE</span><AlertTriangle size={17} /></div><div className="stat-value">{summary.conditions.heavy + summary.conditions.severe}</div><div className="stat-foot"><span className="warning-tag">Requires attention</span></div></article>
          <article className="stat-card"><div className="stat-top"><span>FREE FLOW</span><ArrowUpRight size={17} /></div><div className="stat-value">{summary.conditions.free_flow}</div><div className="stat-foot"><span className="success-tag">Normal movement</span></div></article>
          <article className="stat-card"><div className="stat-top"><span>OBSERVATIONS</span><CarFront size={17} /></div><div className="stat-value">{summary.segments.reduce((total, item) => total + item.vehicle_count, 0).toLocaleString()}</div><div className="stat-foot"><span className="neutral-tag">Latest count per segment</span></div></article>
        </section>

        <section className="content-grid">
          <article className="panel map-panel">
            <div className="panel-heading"><div><h2>Live road network</h2><p>Traffic conditions across monitored locations</p></div><span className="map-chip"><Signal size={13} /> {geo.features.length} mapped</span></div>
            <div className="map-wrap">
              <TrafficMap geo={geo} segments={summary.segments} />
              {geo.features.length === 0 && <div className="map-empty"><MapPin size={22} /><b>No mapped road segments yet</b><span>Add a segment with latitude and longitude to see it here.</span></div>}
            </div>
            <div className="map-legend">{(["free_flow", "moderate", "heavy", "severe", "unknown"] as Condition[]).map((c) => <span key={c}><i className={`legend-dot ${c}`} />{conditionLabels[c]}</span>)}</div>
          </article>

          <article className="panel distribution-panel">
            <div className="panel-heading"><div><h2>Traffic distribution</h2><p>Latest condition by road segment</p></div><Activity size={18} className="muted-icon" /></div>
            <div className="distribution-total"><b>{summary.monitored_segments}</b><span>monitored segments</span></div>
            <div className="distribution-bars">
              {(["free_flow", "moderate", "heavy", "severe", "unknown"] as Condition[]).map((c) => {
                const count = summary.conditions[c] || 0;
                const pct = summary.monitored_segments ? (count / summary.monitored_segments) * 100 : 0;
                return <div className="bar-row" key={c}><div className="bar-label"><span>{conditionLabels[c]}</span><b>{count}</b></div><div className="bar-track"><div className={`bar-fill ${c}`} style={{ width: `${pct}%` }} /></div></div>;
              })}
            </div>
            <div className="distribution-note"><ShieldCheck size={15} /> Conditions use provisional speed thresholds.</div>
          </article>
        </section>

        <section className="panel segments-panel">
          <div className="panel-heading segment-heading"><div><h2>Monitored road segments</h2><p>Latest available traffic observations</p></div><div className="updated-at"><Clock3 size={14} /> Updated {updatedLabel}</div></div>
          <div className="table-tools"><div className="search-box"><Search size={16} /><input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search road or area..." /></div><select value={filter} onChange={(e) => setFilter(e.target.value as "all" | Condition)}><option value="all">All conditions</option><option value="free_flow">Free flow</option><option value="moderate">Moderate</option><option value="heavy">Heavy</option><option value="severe">Severe</option><option value="unknown">No data</option></select></div>
          <div className="table-scroll"><table><thead><tr><th>ROAD / LOCATION</th><th>CONDITION</th><th>AVG. SPEED</th><th>VEHICLES</th><th>LAST OBSERVED</th></tr></thead><tbody>
            {filtered.map((segment) => <tr key={segment.segment_id}><td><b>{segment.segment_name}</b><span>{segment.area || "Lagos"}</span></td><td><span className={`status-pill ${segment.condition}`}><i />{conditionLabels[segment.condition]}</span></td><td>{segment.average_speed_kph == null ? "—" : `${segment.average_speed_kph.toFixed(1)} km/h`}</td><td>{segment.vehicle_count.toLocaleString()}</td><td>{formatTime(segment.observed_at)}</td></tr>)}
            {!loading && filtered.length === 0 && <tr><td colSpan={5} className="empty-row">{summary.segments.length === 0 ? "No traffic observations have been received yet." : "No segments match your search."}</td></tr>}
          </tbody></table></div>
          <div className="table-footer"><span>Showing {filtered.length} of {summary.monitored_segments} segments</span><span><Radio size={13} /> Auto-refreshes every 30 seconds</span></div>
        </section>
        <footer className="footer"><span>URBANFLOW COMMAND <b>0.1.0 MVP</b></span><span>Traffic intelligence for better movement.</span></footer>
      </main>
    </div>
  );
}

export default App;
