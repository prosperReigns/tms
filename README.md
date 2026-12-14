# UrbanFlow MVP

UrbanFlow is a Lagos-focused traffic monitoring and intelligence platform.

## Technology
- **Backend:** Python 3.12, FastAPI, SQLAlchemy
- **Database:** PostgreSQL 16 + PostGIS
- **Migrations:** Alembic
- **Dashboard:** React 18 + TypeScript + Vite + Leaflet
- **Local orchestration:** Docker Compose

## Current MVP capabilities
- Register, update, view and archive road segments with WGS84 coordinates.
- Authenticate staff with short-lived JWT access tokens and Argon2 password hashes.
- Enforce administrator/operator/analyst/viewer role boundaries.
- Record management actions in an audit log.
- Report road incidents with type, severity, occurrence time and WGS84 location.
- Track incident response through reported, acknowledged, dispatched, on-scene, resolved and dismissed states.
- Assign incidents to active administrators/operators and display active incident pins on the authenticated operations map.
- Bootstrap the first administrator through a one-time command.
- Store road locations as PostGIS points.
- Ingest timestamped traffic observations.
- Retrieve the latest traffic condition for a segment.
- Retrieve historical observations for a segment.
- Retrieve a GeoJSON FeatureCollection for mapped segments.
- Retrieve a latest-condition summary across monitored segments.
- View the traffic summary, distribution, mapped locations and segment list in UrbanFlow Command.
- Register camera and GPS devices against monitored road segments.
- Issue individual device credentials, disable devices and rotate compromised credentials.
- Receive authenticated device heartbeats and timestamped traffic observations; monitor last-seen status.

Traffic speed thresholds are provisional and must be calibrated using real measurements from the selected Lagos pilot corridor.

## Run the complete application
1. Install Docker Desktop (or Docker Engine with Compose).
2. Clone the repository and enter its directory.
3. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
4. Edit `.env`. Use strong, unique values for the database password, ingestion key and JWT signing secret. Generate the JWT secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
5. Generate the camera-stream encryption key and add it to `.env`:
   ```bash
   python -m pip install cryptography
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
   ```
   Set the output as `CAMERA_STREAM_ENCRYPTION_KEY`. Keep this key backed up securely; losing it makes saved camera stream addresses unreadable.
6. Start the stack:
   ```bash
   docker compose up --build
   ```

Open:
- **UrbanFlow Command:** http://localhost:5173
- **Backend API docs:** http://localhost:8000/docs
- **Health check:** http://localhost:8000/health

The API container waits for PostgreSQL, applies Alembic migrations, then starts FastAPI. The dashboard refreshes its traffic data every 30 seconds.

## First administrator and authentication

After the stack has started and migrations have completed, create the first administrator:

```bash
docker compose exec api sh -c 'BOOTSTRAP_ADMIN_EMAIL=admin@your-organisation.example BOOTSTRAP_ADMIN_NAME="UrbanFlow Administrator" BOOTSTRAP_ADMIN_PASSWORD="replace-with-a-unique-password-12-chars-minimum" python -m app.create_admin'
```

Use a unique password. The command refuses to overwrite an existing account. Authenticate with `POST /api/v1/auth/login` using JSON containing `email` and `password`. Pass the returned token as `Authorization: Bearer TOKEN`. Access tokens expire after 30 minutes.

Roles: **admin** manages users, segments, incidents and audit records; **operator** manages segments and incidents and views audit records; **analyst** and **viewer** have read access to incident records and their map. Incident reporting is an operational workflow, not an enforcement determination. Status changes are audited; resolved/dismissed incidents are excluded from the active incident map.

## API quick start

Road-network endpoints:
- `POST /api/v1/turn-restrictions` — admin/operator; create a movement rule between two active directed connections sharing a junction.
- `GET /api/v1/turn-restrictions` — authenticated staff; list active rules (or include archived rules with `include_inactive=true`).
- `DELETE /api/v1/turn-restrictions/{restriction_id}` — admin/operator; archive a rule. Archiving a road connection also archives dependent rules.
- `POST /api/v1/segments` — admin/operator
- `PATCH /api/v1/segments/{segment_id}` — admin/operator
- `DELETE /api/v1/segments/{segment_id}` — admin only; archives, never hard-deletes
- `GET /api/v1/segments` and `GET /api/v1/segments/{segment_id}` — read access
- `POST /api/v1/users` and `GET /api/v1/users` — admin only
- `GET /api/v1/audit-logs` — admin/operator
- `POST /api/v1/incidents` — admin/operator; report an incident with timezone-aware `occurred_at` and coordinates
- `GET /api/v1/incidents` and `GET /api/v1/incidents/{incident_id}` — authenticated staff
- `GET /api/v1/incidents/map` — authenticated GeoJSON of unresolved active incidents
- `GET /api/v1/incidents/assignees` — admin/operator; list eligible active response staff
- `PATCH /api/v1/incidents/{incident_id}` — admin/operator; update status, severity, description or assignee

Traffic ingestion remains separate from staff login and requires the server-side `X-Ingestion-Key`. Never expose this key in browser or mobile code. A production deployment should use separate revocable credentials for each trusted ingestion source.

Submit an observation using the returned segment ID:

```http
POST /api/v1/observations
X-Ingestion-Key: YOUR_INGESTION_KEY
Content-Type: application/json
```

```json
{
  "segment_id": "RETURNED-SEGMENT-UUID",
  "observed_at": "2026-12-12T07:00:00Z",
  "vehicle_count": 42,
  "average_speed_kph": 18.5,
  "source": "manual"
}
```

Useful read endpoints include `GET /api/v1/segments/map`, `GET /api/v1/segments/{segment_id}/traffic`, `GET /api/v1/segments/{segment_id}/history` and `GET /api/v1/traffic/summary`.

## Camera and GPS device integration

Administrators and operators can register devices from the **Devices** workspace in UrbanFlow Command. Each device is assigned to one active road segment and receives a unique credential. The full credential is returned only during registration or key rotation; the database stores only its SHA-256 hash. Copy it into the trusted device's secure configuration. If it is lost, rotate the credential and update the device.

Device endpoints:
- `POST /api/v1/devices` — admin/operator; register a camera or GPS tracker. Returns device metadata and a one-time `device_key`.
- `GET /api/v1/devices` — authenticated staff; list device metadata and health timestamps (never returns credentials).
- `PATCH /api/v1/devices/{device_id}` — admin/operator; enable or disable a device.
- `POST /api/v1/devices/{device_id}/rotate-key` — admin/operator; revoke the previous credential and issue a new one-time key.
- `PUT /api/v1/devices/{device_id}/camera-stream` — admin/operator; configure an RTSP/RTSPS URL for a camera. The URL is encrypted before storage and never returned by the API.
- `GET /api/v1/camera-streams` — authenticated staff; view stream health metadata without credentials or URL.
- `DELETE /api/v1/devices/{device_id}/camera-stream` — admin/operator; remove the saved stream configuration.
- `POST /api/v1/device-ingest/heartbeat` — device authentication via `X-Device-Key`.
- `POST /api/v1/device-ingest/observations` — device authentication via `X-Device-Key`; submits `observed_at`, `vehicle_count` and optional `average_speed_kph`. The device's registered segment and device type are attached server-side.

Example device observation:

```http
POST /api/v1/device-ingest/observations
X-Device-Key: uf_dev_YOUR_DEVICE_CREDENTIAL
Content-Type: application/json
```

```json
{
  "observed_at": "2026-12-12T07:00:00Z",
  "vehicle_count": 42,
  "average_speed_kph": 18.5
}
```

Send device credentials only over HTTPS. Store them in a protected device secret store, not source code, browser JavaScript or public mobile builds. A heartbeat updates last-seen time; an accepted observation also updates last-observation time. The dashboard labels a device online when it has checked in within the previous five minutes. This threshold is an initial operational default.

### RTSP camera connectivity worker

The separate `vision-worker` service uses OpenCV/FFmpeg to attempt opening configured camera streams and read one frame on a configurable interval (default 60 seconds). It records online/offline status, last probe time, last successful frame time and a sanitized error. It releases the frame immediately; it does not save or transmit video.

For safety, this initial release accepts only RTSP/RTSPS URLs whose host is a private IP address. Public IPs, localhost, link-local addresses and hostnames are rejected. Ensure the Docker host can route to the camera VLAN/subnet and firewall rules allow the camera's RTSP port. The dashboard shows camera stream health in the Devices workspace.

### ONNX vehicle detection

The worker can optionally run a YOLOv8-style COCO ONNX detector on each sampled frame. It filters the COCO vehicle classes: car, motorcycle, bus and truck. The model must expose a single input and a YOLO output tensor with 80 COCO class scores (84 values per candidate: centre-x, centre-y, width, height, then class scores), in either channel-first or candidate-first layout. Preprocessing uses aspect-preserving letterboxing and class-wise non-maximum suppression.

No model weights are included or downloaded automatically. Obtain and validate a model whose licence permits your intended use, place it in the configured model directory, and set `VISION_ONNX_MODEL_PATH=/models/your-model.onnx`. Set `VISION_MODELS_DIR` if you use a different host directory. Configure `VISION_CONFIDENCE_THRESHOLD` and `VISION_INPUT_SIZE` as needed. The worker uses ONNX Runtime CPU execution by default.

When a model is configured and inference succeeds, one `TrafficObservation` is written for the sampled frame with its detected vehicle count, camera device ID and timestamp. The Devices workspace shows detection readiness, the last inference time and the last frame-level count. Without a model, camera connectivity monitoring continues and detection remains disabled.

Frame-level detections are not unique vehicle passages, hourly traffic flow, or calibrated road occupancy. Average speed remains empty. The worker now supports bounded camera sessions and an ephemeral, camera-local IoU tracker when a virtual counting line is configured. Track IDs are held only in memory and are not persisted or shared across cameras.

Configure a counting line after saving the camera stream. Coordinates are normalized to the frame; the directed line runs from point A to point B. The `positive_direction` label is used when a vehicle crosses from the negative side to the positive side of that directed line; `negative_direction` is used for the reverse crossing:
- `PUT /api/v1/devices/{device_id}/counting-line` — admin/operator; supply normalized image coordinates from 0 to 1 and two distinct direction labels.
- Example body:
  ```json
  {
    "x1": 0.5, "y1": 0.1, "x2": 0.5, "y2": 0.9,
    "positive_direction": "towards Ikeja",
    "negative_direction": "towards Maryland"
  }
  ```
- `GET /api/v1/devices/{device_id}/vehicle-flow` — authenticated staff; retrieve persisted directional aggregate counts, optionally using a timezone-aware `since` query parameter.

The worker processes a bounded stream session (default 20 seconds), runs inference every third frame by default, and releases the camera before the next probe cycle. Configure `VISION_STREAM_SESSION_SECONDS` and `VISION_INFERENCE_EVERY_N_FRAMES`. A vehicle is counted at most once per temporary track. The tracker uses greedy IoU/centroid association; occlusion, dense traffic, camera shake and low frame rates can cause missed or duplicate tracks. Counts require calibration and validation against manually reviewed footage. They are not yet certified traffic-flow measurements.

No model weights are included or downloaded automatically. A green CI run validates software behaviour with synthetic detections, not model accuracy or camera hardware. Validate the model, counting line, direction labels and tracker against representative Lagos camera footage before using counts operationally. Speed estimation, ANPR, cross-camera identity, ONVIF discovery/PTZ and video recording remain out of scope.

## Traffic flow analytics and volume alerts

Authenticated staff can retrieve aggregated directional camera counts through:
- `GET /api/v1/traffic/flow-analytics?hours=24&bucket_minutes=15` — accepts a period of 1–168 hours and bucket sizes of 5, 15 or 60 minutes.
- Optional `segment_id` narrows the result to one active road segment.
- The response includes time buckets, segment totals, direction totals, successful camera-session coverage, and unusual volume increases.

The analytics service compares each current segment/direction bucket with the median of matching weekday/time buckets from the preceding 28 days. A volume alert is only emitted when at least four historical comparison buckets exist and the current count exceeds both the median by at least five crossings and 1.75 times the median. These are initial screening thresholds, not a validated incident detector.

A successful camera session now writes a directional sample for both configured directions, including zero-count samples. This allows the dashboard to distinguish a successful zero-crossing session from a period with no camera data. Buckets are labelled with coverage quality; missing samples must never be interpreted as zero traffic.

The dashboard's **Traffic flow intelligence** panel provides 6-hour, 24-hour, 3-day and 7-day views, 5/15/60-minute buckets, segment comparisons, direction totals and volume-surge alerts. Historical baseline comparisons require sufficient recorded data and will naturally be unavailable during the initial pilot period.

**Important:** these analytics measure detected line crossings, not speed, queue length or road occupancy. A rise or fall in volume is not by itself proof of congestion. The congestion assessment remains explicitly `not_assessed` until calibrated speed/occupancy measurements are available. Alerts are operational prompts for human review, not enforcement evidence. No synthetic traffic records are generated to fill gaps.


## Real-time congestion assessment and short-term prediction

UrbanFlow separates measured congestion from camera vehicle counts. A camera's frame-level detections and directional line-crossing totals are never converted into speed or occupancy estimates.

### Calibrate a road segment

An administrator or operator can set a segment's validated free-flow reference in **Road network management** using the field **Validated free-flow speed (km/h)**. Leave this blank until field measurements have established a defensible reference for that specific segment. The API accepts the same field when creating or updating a segment:
- `POST /api/v1/segments` and `PATCH /api/v1/segments/{segment_id}` — optional `free_flow_speed_kph`, constrained to values above 0 and at most 200 km/h.

The reference is a calibration input, not a statutory speed limit. Do not copy a generic road-class value across Lagos roads without validation.

### Current congestion

- `GET /api/v1/traffic/congestion?window_minutes=30` — authenticated staff; returns an assessment for each active segment.
- Uses the median of actual non-negative `average_speed_kph` observations in the requested rolling window.
- Requires at least three speed observations across at least two populated 10-minute buckets.
- Compares the measured median with the segment's configured free-flow reference. Initial ratio bands are: free-flow >=70%, moderate >=50%, heavy >=30%, severe below 30%.
- A congested classification is only confirmed when at least two populated 10-minute buckets indicate congestion. Otherwise the status remains `insufficient_data`.
- Segments without a configured reference are `not_calibrated`. Confidence and sample coverage are returned with each assessment.

These are transparent initial screening bands, not validated Lagos-wide thresholds. Calibrate them against representative field data before operational use.

### 30-minute speed outlook

- `GET /api/v1/traffic/predictions?horizon_minutes=30` — authenticated staff; returns a per-segment trend extrapolation for 10–60 minutes.
- Uses ordinary least-squares extrapolation over recent 10-minute median speed buckets.
- Requires at least six real speed observations across three recent buckets. Otherwise the prediction is explicitly unavailable.
- Returns the predicted speed, threshold band, sample coverage, trend and method explanation.

This is a baseline trend indicator, not a machine-learning model, guaranteed prediction, journey-time estimate or route recommendation. Forecast quality must be evaluated against held-out corridor observations before operational reliance.

### Supplying measured speed

Trusted GPS devices or other validated traffic sensors can submit `average_speed_kph` through `POST /api/v1/device-ingest/observations` using their individual device credentials. The existing camera vision worker intentionally submits `average_speed_kph=null` because a single video frame and vehicle count do not establish road speed. No synthetic speed data is generated.


## Junction movement restrictions

UrbanFlow supports operator-managed turn rules between two directed road connections. The incoming connection must end at the same road segment where the outgoing connection begins. Rules are audited and enforced by the route planner's edge-state shortest-path search.

- **Prohibited movement** blocks only the selected incoming-to-outgoing movement.
- **Only permitted movement** allows the selected movement and blocks other outgoing movements from that incoming connection. Multiple active `only` rules for the same incoming connection form the permitted set.
- Rules require an operator-supplied description / authority reference. The system does not infer legal restrictions from road geometry, traffic signs, map data or observed driver behaviour.
- Creating a rule requires two active connections meeting at a common segment. Duplicate active movement rules are rejected.
- Archiving a road connection also archives turn rules that reference it. Rules can be individually archived without deleting the audit history.
- The public `GET /api/v1/routes/plan` endpoint applies active rules during path search, not merely after a route is selected. If restrictions leave no valid route, the planner reports no connected route rather than returning a prohibited movement.

The first version supports persistent movement restrictions only. Time-of-day schedules, vehicle-class exemptions, temporary works, conditional permissions and jurisdiction-specific sign inventories are not yet implemented. Do not enter unverified restrictions: incorrect rules can make valid routes unavailable or direct a route around an incorrectly modelled movement. Validate every rule against current road signs, traffic orders and field evidence.

## Route intelligence and road graph

UrbanFlow includes an explainable pilot route planner over an explicitly configured directed graph of road segments.

### Build the graph

1. Register active road segments with mapped WGS84 latitude/longitude points.
2. Configure a validated free-flow speed for each segment. This is used only as a fallback when no fresh speed observation is available.
3. In **Road network management → Directed road connections**, connect consecutive segments in the direction traffic can travel. Enter the measured or otherwise validated connection distance in kilometres.
4. Add a separate reverse connection where traffic can travel in the opposite direction. Connections are directed; the system does not assume every road is two-way.

Management API:
- `POST /api/v1/road-connections` — admin/operator creates a directed connection.
- `GET /api/v1/road-connections` — authenticated staff list active connections.
- `GET /api/v1/road-connections?include_inactive=true` — include archived connections.
- `DELETE /api/v1/road-connections/{connection_id}` — admin/operator archives a connection.

### Plan a route

`GET /api/v1/routes/plan` requires an authenticated staff token and accepts:
- `origin_latitude`, `origin_longitude`
- `destination_latitude`, `destination_longitude`
- `alternatives` from 1 to 3 (default 3)

The API snaps each endpoint to its nearest mapped active road segment, only if it is within 2 km. It then uses Dijkstra shortest travel-time search over the configured directed graph. Up to two alternatives are generated by excluding individual edges from the primary route.

For every route the response reports estimated minutes, distance, ordered segments, per-segment speed source, active incident warnings, and data coverage:
- Fresh measured speed observations (no older than 15 minutes) are preferred.
- If no fresh observation exists, the segment's operator-configured free-flow reference is used and labelled `calibrated_fallback`.
- Segments with neither a fresh measured speed nor a configured reference are not routable.
- Active reported road closures linked to a segment block routes through that segment.
- Other active incidents appear as warnings; no arbitrary delay penalty is invented.

### Limitations

This is a pilot graph router, not turn-by-turn navigation, a live traffic guarantee or a validated journey-time service. Route completeness depends on the manually configured road graph, segment coordinates and connection distances. The speed cost uses the mean of the endpoint segment speeds for each connection. The route planner currently requires staff authentication; commuter-facing Navigate access, GPS geolocation, map-matched road geometry, turn restrictions, route caching, traffic-aware learned ETA models and independent route validation remain future work. Do not treat a route as complete until the corridor graph has been checked against authoritative road-network data and field journeys.

## Security boundary

This is an MVP authentication baseline, not yet a production identity platform. Use HTTPS, keep JWT and ingestion secrets private, rotate secrets, configure allowed dashboard origins, and add account lockout, MFA and session revocation before public rollout. Audit logs are append-only through the API, but database administrators can still alter them. Do not submit personally identifying vehicle/driver data. Traffic observations are operational data, not proof of an offence.

## Automated checks

GitHub Actions runs backend unit tests, applies database migrations against PostGIS, and builds the TypeScript dashboard on pushes and pull requests. The checks are a guardrail; a green build does not replace corridor field validation or a security review.

Run backend tests locally from the repository root:

```bash
cd backend
python -m pip install -r requirements.txt
DATABASE_URL=postgresql+psycopg2://urbanflow:urbanflow@localhost:5432/urbanflow INGESTION_KEY=local-test-key python -m pytest
```

## Database migrations
Migration scripts live in `backend/migrations/versions`. The container applies them at startup. Do not edit an already-applied migration; create a new revision for schema changes.


## Navigate commuter experience

The commuter route planner is available at `/navigate` in the web frontend. The authority dashboard also links to it through **Commuter Navigate**.

- Enter origin and destination as latitude/longitude pairs, or use the browser's location permission to populate the origin.
- The client calls the read-only `GET /api/v1/routes/plan` endpoint without staff credentials. It returns route geometry, estimated travel time, segment speed provenance, and linked incident warnings only.
- Select among up to three route options; the selected path is drawn over OpenStreetMap tiles.
- Location is used in the browser to populate the origin and is not sent until the user requests a route. No account or location history is created.
- The endpoint is read-only and does not expose authority management, user, device, or audit APIs. Deployments should apply gateway-level rate limiting and HTTPS before public production use.

**Pilot limitations:** the planner currently accepts coordinates rather than place-name search, uses the configured directed road graph, and is not turn-by-turn navigation. Travel times are estimates, not guaranteed ETAs. Missing measured speeds may use configured free-flow reference speeds; road sections without a usable speed are excluded. Incident reports appear as warnings and are not verified conditions.


### Navigate: place search and route updates

The commuter experience at `/navigate` supports place-name suggestions around Lagos through the Photon geocoding service (OpenStreetMap data). Search phrases are sent to Photon to resolve locations; coordinates can also be entered directly. The commuter's device location is requested only after tapping **Use my current location**.

After a route is calculated, periodic route refresh is enabled by default and checks the same origin/destination every 60 seconds while the page remains open. The interface reports when the recommended path or estimated time changes and preserves the previously selected path when it remains available. Users can turn periodic refresh off. This is periodic route re-planning, not turn-by-turn navigation, background tracking, or a push-based live traffic feed.


## UrbanFlow Navigate mobile app (Expo)

The native commuter app lives in `mobile/` and targets Android and iOS using Expo SDK 54.

### Run on a phone with Expo Go

1. Install Node.js LTS and the Expo Go app on your Android or iOS device.
2. From the repository root, enter the mobile project and install dependencies:
   ```bash
   cd mobile
   npm install
   ```
3. Copy `.env.example` to `.env` and set `EXPO_PUBLIC_API_URL` to the backend's reachable LAN or HTTPS address. For a phone on the same Wi-Fi as your development computer, use that computer's LAN IP (for example `http://192.168.1.10:8000`), not `localhost`. The phone must be able to reach port 8000.
4. Start Expo:
   ```bash
   npx expo start
   ```
5. Scan the QR code with Expo Go.

The app includes Lagos place search, foreground location permission requested only when the commuter taps the location action, route alternatives, incident warnings, an OpenStreetMap route map, and optional 60-second route refresh. It calls the read-only `GET /api/v1/routes/plan` endpoint.

### Mobile configuration and limitations

- `EXPO_PUBLIC_API_URL` is embedded in the client bundle; it is an endpoint URL, never a secret.
- The location permission is foreground-only. The app does not request background tracking or store location history.
- Photon place search sends the entered search text to the Photon service. OpenStreetMap map tiles and Leaflet assets require internet access.
- The backend must have a configured directed road graph and calibrated or measured speed data for routes to be available.
- The app is a route-planning pilot, not turn-by-turn navigation or a guaranteed live ETA. Periodic refresh is not a push-based traffic feed.
- Android/iOS store builds, signing credentials, and production API hosting still need to be configured before public distribution.


### Navigate: foreground GPS and route deviation guidance

The Expo app can start a foreground-only GPS session after the commuter explicitly taps **Start live navigation** and grants location permission. The app updates the current-position marker, checks GPS fixes against the selected route's mapped segment reference points, and gives a spoken alert after repeated fixes more than 250 metres from those reference points. The commuter can update the route origin from the latest GPS position and request a new route. Tracking can be stopped at any time and is not configured for background operation.

**Important limitation:** the current route API returns representative road-segment coordinates, not surveyed road centerlines or turn geometry. The deviation check is therefore approximate and can produce false alerts. It is not a lane-level or turn-by-turn navigation system. No continuous location history is uploaded or stored by this feature. Do not rely on it as the sole source of driving directions.


### Navigate: saved routes and poor-network fallback

The Expo app stores the most recently calculated route locally on the device using AsyncStorage. On a later launch it can restore that route and its origin/destination coordinates without contacting the route API. If a route refresh fails, the last displayed route is retained instead of being cleared. A clearly labelled saved-route notice shows when the route was cached and warns that travel-time estimates and incident information may be stale.

This is a last-route fallback, not offline navigation: Photon place search, OpenStreetMap map tiles, GPS permissions, and new route calculations still require their respective network or device services. The app does not cache map tiles, queue requests, or claim that cached traffic conditions are current. The saved route is stored locally and is not uploaded by this feature.


### Operator-supplied road centerlines

UrbanFlow now supports optional, operator-supplied WGS84 road centerlines for each active road segment. An administrator or operator can set a centerline with `PUT /api/v1/segments/{segment_id}/geometry` using JSON `{"coordinates":[[3.3790,6.5240],[3.3800,6.5250]]}`. Coordinates are longitude, latitude (GeoJSON order), with 2–5,000 vertices. Geometry can be cleared with `DELETE /api/v1/segments/{segment_id}/geometry`. Both actions are role-protected and audited. The route planner returns a `geometry` array in latitude/longitude order for mapped segments and labels its source as `operator_supplied` or `representative_point`. Web and mobile route maps draw supplied centerlines where available.

This is a geometry foundation, not a complete turn-by-turn engine. Existing road segments have no centerline until an operator imports or verifies one. Representative-point fallbacks are not accurate road paths. Do not treat unverified geometry as surveyed truth or use it for enforcement. Directional turn instructions, snapping to road edges and navigation-grade map matching remain future work.


### Navigate: geometry-backed junction guidance

The route API returns an optional `maneuvers` array for transitions between consecutive road segments. It calculates a bearing from the final two vertices of the incoming centerline and the first two vertices of the outgoing centerline, then classifies the signed heading change as continue, bear, turn, sharp turn or U-turn. Each item includes connected segment IDs, junction coordinate, approximate distance from route start and the measured gap between centerline endpoints.

An instruction is emitted only when both centerlines are operator-supplied, contain at least two vertices, are digitized in the direction represented by the directed road connection, and their connecting endpoints are within 40 metres. Missing or disconnected geometry produces no maneuver rather than a guessed instruction. The distance is cumulative configured connection distance, not GPS-derived distance-to-turn. Web and mobile clients display these geometry-backed junction hints.

This is an initial geometry-derived guidance layer, not navigation-grade turn-by-turn guidance. It does not model lane choice, turn restrictions, complex junction layouts, roundabouts, road access rules or live distance-to-maneuver. Operators must verify line orientation, junction alignment and road connectivity against authoritative data and field journeys before relying on the hints.


### Road network topology validation workspace

Administrators and operators can run a read-only diagnostic from **Command → Road network → Validate road network**. The authenticated endpoint `GET /api/v1/road-network/validation` checks active segments and directed connections for missing representative locations, missing centerlines, isolated segments, disconnected weak components, connections referencing inactive/missing segments, and likely centerline direction mismatches.

For each directed edge, the expected junction is the final coordinate of the source LineString to the first coordinate of the target LineString. A gap of at most 40 metres is reported as geometrically verified. If another endpoint pairing is within tolerance and closer, the diagnostic flags a possible direction mismatch; otherwise it reports a disconnected junction. The response includes per-segment connection degrees and issue counts. This is a review aid, not an automatic repair tool: it never reverses geometry, creates connections, or invents missing road data.

The API is restricted to administrators and operators. The CORS policy also permits the existing operator geometry `PUT` endpoint from the configured web client.


### Road geometry GeoJSON import and export

The **Command → Road network → Road geometry import / export** workspace supports a controlled centerline round-trip:

1. Use **Export existing GeoJSON** to download active operator-supplied centerlines. The exported GeoJSON FeatureCollection includes each existing segment's UUID as both `segment_id` and `id`, plus its name and area.
2. Edit the LineString geometries in a GIS tool while preserving the segment ID property. Coordinates must remain WGS84 longitude/latitude order.
3. Select the edited `.geojson` or `.json` file. The browser checks the FeatureCollection, LineString type, matching active segment IDs, duplicate IDs, WGS84 bounds, vertex counts and file size, then previews the lines on an OpenStreetMap map.
4. Explicitly confirm **Confirm and import centerlines** to replace the selected centerlines. The server independently validates the payload and applies the complete batch in one database transaction. If any segment ID is unknown or archived, the whole import is rejected without changing any geometry.
5. Run **Validate road network** and review junction alignment and topology issues before relying on the data for route planning.

The API is restricted to administrators and operators:
- `GET /api/v1/segments/geometry/geojson` — export active centerlines as GeoJSON.
- `PUT /api/v1/segments/geometry/bulk` — atomically import 1–200 existing active segment geometries. Each item contains `segment_id` and `coordinates`; each LineString has 2–5,000 vertices.

This workflow does not create road segments, connections or inferred geometry. It does not automatically reverse lines, snap endpoints, repair intersections or certify source accuracy. Import only authoritative or field-verified road centerlines; the preview is a visual review aid, not proof of positional accuracy. Existing geometry for each selected segment is overwritten only after explicit confirmation.


### Interactive road centerline editor

The Command road-network workspace also includes an interactive map editor for administrators and operators. Select an active road segment and load its currently stored centerline (if any). Click the map to append vertices, drag a vertex to reposition it, remove individual vertices from their popups, undo the last added vertex, reverse the entire line direction, or clear the draft. The map zooms to the loaded geometry. Saving requires at least two distinct vertices and an explicit confirmation; it uses the audited single-segment `PUT /api/v1/segments/{segment_id}/geometry` endpoint. A segment with no existing centerline can be drawn from scratch.

The editor offers optional snapping to other operator-supplied centerlines, with an explicit 5, 10, 15, 20 or 30 metre tolerance. It never snaps to basemap artwork or to the line currently being edited. Nearby directed-junction suggestions compare the selected line end with another line start within 40 metres; each suggestion requires the operator to enter a validated connection distance and explicitly confirm creation through the existing audited road-connection API. Suggestions are not proof of a legal or traversable junction, do not infer intersections from line crossings, and do not create reverse-direction edges. Operators must verify road alignment, direction and permitted movement against authoritative mapping and field checks. After editing, run topology validation. The GeoJSON import/export workflow remains available for bulk editing in GIS tools.


## Operational readiness: health checks and database recovery

The Compose stack includes container health checks for PostgreSQL, the API and the dashboard. The API health endpoint checks database connectivity; it is a readiness check, not a complete end-to-end monitoring system. The PostgreSQL port is bound to `127.0.0.1` on the host so it is not exposed directly to the LAN by default. Do not publish it publicly.

### Create a database backup

Run from the repository root on the host that runs Docker Compose:

```bash
chmod +x scripts/backup-db.sh scripts/restore-db.sh
./scripts/backup-db.sh
```

The script writes a timestamped PostgreSQL custom-format dump under `backups/` (or `BACKUP_DIR=/secure/path ./scripts/backup-db.sh`) and creates a SHA-256 checksum file. Backups are not automatically uploaded off-host. Copy them to access-controlled, encrypted off-site storage and protect them as sensitive operational data. Back up the `CAMERA_STREAM_ENCRYPTION_KEY` separately in a secure secret manager: database backups alone cannot decrypt saved camera stream URLs if that key is lost.

### Restore a database backup

```bash
./scripts/restore-db.sh backups/urbanflow-YYYYMMDDTHHMMSSZ.dump
```

Restore is destructive: it replaces objects/data in the configured UrbanFlow database. The script asks for an explicit confirmation, stops the API, vision worker and dashboard to prevent concurrent writes, restores the dump, and restarts those services. Verify the backup checksum before restoring. Test restores in a separate environment before relying on this process for disaster recovery.

### Before exposing a pilot deployment to the internet

- Set `ENVIRONMENT=production` and use unique, high-entropy database, ingestion and JWT secrets.
- Keep `CAMERA_STREAM_ENCRYPTION_KEY` backed up securely and restrict who can access it.
- Put the API and dashboard behind a maintained HTTPS reverse proxy; do not expose the development Vite server directly to the public internet.
- Restrict inbound network access to only the required HTTPS entry point and trusted device networks. PostgreSQL is host-loopback only in the supplied Compose file.
- Configure off-host encrypted backups and a tested recovery schedule; the included scripts are manual tools, not a scheduled backup service.
- Review access roles, device credentials, camera network isolation, retention requirements and the Nigeria Data Protection Act 2023 obligations with the pilot data controller.
- Confirm camera models, road centerlines, speed calibration and traffic-control restrictions against authoritative field data before using route estimates operationally.

These controls improve local deployment and recovery, but do not by themselves constitute a production security certification, high-availability design, or a managed monitoring/backup service.


## Production deployment (single-server pilot)

A separate production Compose stack is provided; the original `docker-compose.yml` remains the local development stack. Production serves the built React app from Nginx, proxies API requests on the same origin, and uses Caddy for automatic HTTPS. PostgreSQL and FastAPI have no published host ports in this deployment.

1. Point a real DNS name (for example, `traffic.your-organisation.ng`) to the server's public IP. Allow inbound TCP 80/443 and, if desired, UDP 443. Keep SSH restricted to administrators.
2. Install Docker Engine and the Docker Compose plugin, clone this repository, and copy `.env.production.example` to `.env.production`.
3. Generate separate URL-safe secrets:
   ```bash
   openssl rand -hex 32  # POSTGRES_PASSWORD
   openssl rand -hex 32  # INGESTION_KEY
   openssl rand -hex 32  # JWT_SECRET
   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"  # camera key
   ```
   Set the real `DOMAIN`, `ACME_EMAIL` and generated values in `.env.production`. Keep this file out of source control.
4. Run the preflight checks and start production:
   ```bash
   chmod +x scripts/preflight-production.sh
   ./scripts/preflight-production.sh .env.production
   docker compose --env-file .env.production -f docker-compose.prod.yml up -d --build
   docker compose --env-file .env.production -f docker-compose.prod.yml ps
   ```
5. Wait for Caddy to obtain a certificate, then open `https://YOUR_DOMAIN`. Check `https://YOUR_DOMAIN/health`. The API is available under the same HTTPS origin at `/api/v1`; the development Vite server and database are not public.
6. Create the first administrator using the production Compose file:
   ```bash
   docker compose --env-file .env.production -f docker-compose.prod.yml exec api sh -c 'BOOTSTRAP_ADMIN_EMAIL=admin@your-organisation.example BOOTSTRAP_ADMIN_NAME="UrbanFlow Administrator" BOOTSTRAP_ADMIN_PASSWORD="REPLACE_WITH_A_UNIQUE_PASSWORD" python -m app.create_admin'
   ```
7. For the Expo app, set `EXPO_PUBLIC_API_URL=https://YOUR_DOMAIN` in the mobile environment and rebuild/restart the app as appropriate. Do not use localhost in a phone build.

The production stack requires a real public DNS name and outbound certificate-authority access. Do not use placeholder credentials or expose Docker, PostgreSQL, Vite or the API port directly. Keep `.env.production`, Caddy state and database backups protected. The production Compose file is a single-host pilot deployment, not high availability.

### Production backup and restore

The backup/restore scripts accept `COMPOSE_FILE` and `ENV_FILE` so they target the correct stack:

```bash
COMPOSE_FILE=docker-compose.prod.yml ENV_FILE=.env.production ./scripts/backup-db.sh
COMPOSE_FILE=docker-compose.prod.yml ENV_FILE=.env.production ./scripts/restore-db.sh backups/urbanflow-YYYYMMDDTHHMMSSZ.dump
```

A restore replaces the configured database. Test it against a separate environment first. Store off-host encrypted backups and the camera encryption key separately.

## First-corridor field validation

Use [docs/pilot-field-validation.md](docs/pilot-field-validation.md) and the blank [templates/pilot_observation_log.csv](templates/pilot_observation_log.csv) before connecting a corridor. The protocol requires independently reviewed manual counts, per-direction and per-class comparisons, verified road topology, speed calibration, incident review and route legality checks. The CSV is a blank template, not real observations.

Do not claim the corridor is live or validated until the relevant authority has approved it, real devices or approved probe feeds are connected, the field reference observations have been collected, and the pre-agreed acceptance gates have passed. No Lagos corridor, agency permission, live feed or measured traffic dataset is included by this commit.


## Automated application testing

UrbanFlow has separate layers of automated checks:

- **Backend unit and domain tests:** run with `cd backend && python -m pytest -q`.
- **Backend HTTP authentication tests:** exercise the real FastAPI login and current-user endpoints against the isolated PostgreSQL database used by CI. They create uniquely named test accounts and remove them after each test.
- **Web browser end-to-end tests:** run with `cd frontend && npm install && npx playwright install chromium && npm run test:e2e`. Playwright opens the actual Vite application in Chromium and tests staff sign-in success/failure, credential input, and commuter route-form submission/rendering.
- **Frontend production build and mobile typecheck:** remain separate CI jobs.

The browser suite intercepts API calls with explicitly synthetic fixtures. This verifies frontend interactions and response handling without writing to a live backend or production database. It does not claim that mocked browser responses prove backend correctness. Backend authentication is checked separately through HTTP-level tests. GPS hardware, camera streams, third-party geocoding, real traffic feeds, and production infrastructure require dedicated environment or field tests and are not simulated as real.

Run the complete local test workflow:

```bash
# Backend (requires a migrated, isolated PostGIS test database)
cd backend
python -m pip install -r requirements.txt
alembic upgrade head
python -m pytest -q

# Web browser tests
cd ../frontend
npm install
npx playwright install chromium
npm run test:e2e

# Existing web build and mobile static checks
npm run build
cd ../mobile
npm install
npm run typecheck
```

Never point test configuration at a production database or use real staff credentials in test fixtures. Browser tests must use synthetic identities only. CI runs the browser suite independently and uploads Playwright screenshots, videos and traces for failed runs.
