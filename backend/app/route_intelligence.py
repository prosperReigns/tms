"""Explainable route planning over a directed, operator-configured road graph."""
from heapq import heappop, heappush
from itertools import count
from math import asin, cos, radians, sin, sqrt


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0088
    d_lat, d_lon = radians(lat2 - lat1), radians(lon2 - lon1)
    value = sin(d_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lon / 2) ** 2
    return 2 * radius * asin(sqrt(value))


def _shortest_path(origin, destination, edges, speed_inputs, closed_segments, banned_edges, turn_restrictions=None):
    """Dijkstra over (segment, incoming connection) states so turn rules are enforceable."""
    turn_restrictions = turn_restrictions or []
    prohibited = {}
    only_allowed = {}
    for rule in turn_restrictions:
        if not rule.get("is_active", True):
            continue
        incoming, outgoing = rule["incoming_connection_id"], rule["outgoing_connection_id"]
        if rule["restriction_type"] == "prohibited":
            prohibited.setdefault(incoming, set()).add(outgoing)
        elif rule["restriction_type"] == "only":
            only_allowed.setdefault(incoming, set()).add(outgoing)

    adjacency = {}
    for edge in edges:
        source, target, edge_id = edge["from"], edge["to"], edge["id"]
        if edge_id in banned_edges or source in closed_segments or target in closed_segments:
            continue
        if source not in speed_inputs or target not in speed_inputs:
            continue
        speed = (speed_inputs[source]["speed_kph"] + speed_inputs[target]["speed_kph"]) / 2
        if speed <= 0:
            continue
        minutes = edge["distance_km"] / speed * 60
        adjacency.setdefault(source, []).append((target, edge_id, edge["distance_km"], minutes))

    # State includes the connection used to enter the current segment.
    initial = (origin, None)
    sequence = count()
    queue = [(0.0, next(sequence), origin, None, [origin], [])]
    best = {initial: 0.0}
    while queue:
        cost, _, node, incoming_edge, path, used_edges = heappop(queue)
        if cost != best.get((node, incoming_edge)):
            continue
        if node == destination:
            return {"cost": cost, "path": path, "edges": used_edges}
        for target, edge_id, distance, minutes in adjacency.get(node, []):
            if incoming_edge is not None:
                if edge_id in prohibited.get(incoming_edge, set()):
                    continue
                allowed = only_allowed.get(incoming_edge)
                if allowed and edge_id not in allowed:
                    continue
            next_cost = cost + minutes
            next_state = (target, edge_id)
            if next_cost < best.get(next_state, float("inf")):
                best[next_state] = next_cost
                heappush(queue, (next_cost, next(sequence), target, edge_id, path + [target],
                                 used_edges + [{"id": edge_id, "distance_km": distance, "minutes": minutes}]))
    return None


def plan_route_options(origin, destination, edges, speed_inputs, closed_segments,
                       incident_by_segment, alternatives=3, turn_restrictions=None):
    if origin in closed_segments:
        return {"routes": [], "reason": "The snapped origin segment has an active reported road closure."}
    if destination in closed_segments:
        return {"routes": [], "reason": "The snapped destination segment has an active reported road closure."}
    primary = _shortest_path(origin, destination, edges, speed_inputs, closed_segments, set(), turn_restrictions)
    if primary is None:
        return {"routes": [], "reason": "No connected route can be calculated. Check road connections, closures and speed calibration."}
    candidates = [primary]
    if alternatives > 1:
        for edge in primary["edges"]:
            candidate = _shortest_path(origin, destination, edges, speed_inputs,
                                       closed_segments, {edge["id"]}, turn_restrictions)
            if candidate and all(candidate["path"] != item["path"] for item in candidates):
                candidates.append(candidate)
    candidates.sort(key=lambda item: item["cost"])
    routes = []
    for index, candidate in enumerate(candidates[:alternatives], start=1):
        path = candidate["path"]
        segment_details = [{
            "segment_id": key,
            "speed_kph": round(speed_inputs[key]["speed_kph"], 1),
            "speed_source": speed_inputs[key]["source"],
            "observed_at": speed_inputs[key].get("observed_at"),
            "incidents": incident_by_segment.get(key, []),
        } for key in path]
        distance = sum(edge["distance_km"] for edge in candidate["edges"])
        measured = sum(1 for item in segment_details if item["speed_source"] == "measured")
        routes.append({
            "rank": index,
            "estimated_minutes": round(candidate["cost"], 1),
            "distance_km": round(distance, 2),
            "segment_count": len(path),
            "measured_speed_segments": measured,
            "fallback_speed_segments": len(path) - measured,
            "data_quality": "measured" if measured == len(path) else "mixed" if measured else "calibrated_estimate",
            "segments": segment_details,
            "warnings": [f"Active incident: {incident['title']} ({incident['severity']})"
                         for item in segment_details for incident in item["incidents"]],
        })
    return {"routes": routes, "reason": None}


def _bearing_degrees(start, end):
    """Initial bearing clockwise from north; points are (longitude, latitude)."""
    lon1, lat1 = radians(start[0]), radians(start[1])
    lon2, lat2 = radians(end[0]), radians(end[1])
    d_lon = lon2 - lon1
    y = sin(d_lon) * cos(lat2)
    x = cos(lat1) * sin(lat2) - sin(lat1) * cos(lat2) * cos(d_lon)
    from math import atan2
    return (atan2(y, x) * 180 / 3.141592653589793 + 360) % 360


def classify_turn(incoming_bearing, outgoing_bearing):
    """Classify a signed heading change. Positive angles are right turns."""
    delta = (outgoing_bearing - incoming_bearing + 180) % 360 - 180
    magnitude = abs(delta)
    if magnitude < 25:
        kind, instruction = "straight", "Continue straight"
    elif magnitude < 45:
        kind = "slight_right" if delta > 0 else "slight_left"
        instruction = "Bear right" if delta > 0 else "Bear left"
    elif magnitude < 135:
        kind = "right" if delta > 0 else "left"
        instruction = "Turn right" if delta > 0 else "Turn left"
    elif magnitude < 170:
        kind = "sharp_right" if delta > 0 else "sharp_left"
        instruction = "Make a sharp right" if delta > 0 else "Make a sharp left"
    else:
        kind, instruction = "uturn", "Make a U-turn"
    return {"type": kind, "instruction": instruction, "turn_angle_degrees": round(delta, 1)}


def build_route_maneuvers(segment_ids, geometries, edge_distances, junction_tolerance_m=40):
    """Infer maneuvers only where directed operator centerlines meet."""
    maneuvers = []
    distance_so_far = 0.0
    for source, target in zip(segment_ids, segment_ids[1:]):
        source_line, target_line = geometries.get(source), geometries.get(target)
        connection_distance = edge_distances.get((source, target))
        if not source_line or not target_line or connection_distance is None:
            distance_so_far += connection_distance or 0.0
            continue
        if len(source_line) < 2 or len(target_line) < 2:
            distance_so_far += connection_distance
            continue
        incoming_start, junction_a = source_line[-2], source_line[-1]
        junction_b, outgoing_end = target_line[0], target_line[1]
        gap = haversine_km(junction_a[1], junction_a[0], junction_b[1], junction_b[0]) * 1000
        if gap <= junction_tolerance_m:
            turn = classify_turn(_bearing_degrees(incoming_start, junction_a),
                                 _bearing_degrees(junction_b, outgoing_end))
            maneuvers.append({
                **turn, "from_segment_id": source, "to_segment_id": target,
                "junction": {"latitude": (junction_a[1] + junction_b[1]) / 2,
                             "longitude": (junction_a[0] + junction_b[0]) / 2},
                "distance_from_route_start_km": round(distance_so_far + connection_distance, 3),
                "geometry_gap_m": round(gap, 1),
            })
        distance_so_far += connection_distance
    return maneuvers


def validate_road_network_topology(segments, connections, endpoint_tolerance_m=40):
    """Report data-quality issues without changing or guessing road topology."""
    by_id = {str(item["id"]): item for item in segments}
    incoming = {key: 0 for key in by_id}
    outgoing = {key: 0 for key in by_id}
    issues, valid_connections, disconnected_connections = [], 0, 0
    adjacency = {key: set() for key in by_id}

    def add_issue(code, severity, message, segment_ids=None, connection_id=None, **details):
        issues.append({"code": code, "severity": severity, "message": message,
                       "segment_ids": list(segment_ids or []), "connection_id": connection_id, **details})

    for key, segment in by_id.items():
        geometry = segment.get("geometry")
        if not segment.get("has_location"):
            add_issue("missing_map_location", "warning", f"{segment.get('name', key)} has no representative map location.", [key])
        if not geometry or len(geometry) < 2:
            add_issue("missing_centerline", "warning", f"{segment.get('name', key)} has no usable operator-supplied centerline.", [key])
        elif len(set(tuple(point) for point in geometry)) < 2:
            add_issue("invalid_centerline", "error", f"{segment.get('name', key)} has fewer than two distinct centerline points.", [key])

    for edge in connections:
        source, target = str(edge["from"]), str(edge["to"])
        edge_id = str(edge.get("id", ""))
        if source not in by_id or target not in by_id:
            disconnected_connections += 1
            add_issue("connection_to_inactive_or_missing_segment", "error",
                      "A directed connection references a segment that is not active or available.", [source, target], edge_id)
            continue
        outgoing[source] += 1
        incoming[target] += 1
        adjacency[source].add(target)
        adjacency[target].add(source)
        source_line, target_line = by_id[source].get("geometry"), by_id[target].get("geometry")
        if not source_line or len(source_line) < 2 or not target_line or len(target_line) < 2:
            add_issue("junction_unverifiable_missing_geometry", "warning",
                      "This connection cannot be geometrically checked until both centerlines are supplied.", [source, target], edge_id)
            continue
        expected_gap = haversine_km(source_line[-1][1], source_line[-1][0],
                                    target_line[0][1], target_line[0][0]) * 1000
        if expected_gap <= endpoint_tolerance_m:
            valid_connections += 1
            continue
        disconnected_connections += 1
        alternate_gaps = [
            haversine_km(source_line[0][1], source_line[0][0], target_line[0][1], target_line[0][0]) * 1000,
            haversine_km(source_line[-1][1], source_line[-1][0], target_line[-1][1], target_line[-1][0]) * 1000,
            haversine_km(source_line[0][1], source_line[0][0], target_line[-1][1], target_line[-1][0]) * 1000,
        ]
        likely_reversed = min(alternate_gaps) < expected_gap and min(alternate_gaps) <= endpoint_tolerance_m
        add_issue(
            "possible_centerline_direction_mismatch" if likely_reversed else "disconnected_junction",
            "error",
            ("The directed connection may use a centerline digitized in the wrong direction."
             if likely_reversed else "The end of the source centerline does not meet the start of the target centerline."),
            [source, target], edge_id, expected_gap_m=round(expected_gap, 1),
            closest_alternative_gap_m=round(min(alternate_gaps), 1), tolerance_m=endpoint_tolerance_m,
        )

    isolated = []
    for key, segment in by_id.items():
        if incoming[key] + outgoing[key] == 0:
            isolated.append(key)
            add_issue("isolated_segment", "warning", f"{segment.get('name', key)} has no active incoming or outgoing road connections.", [key])

    component_count, unseen = 0, set(by_id)
    while unseen:
        component_count += 1
        stack = [unseen.pop()]
        while stack:
            neighbours = adjacency[stack.pop()] & unseen
            unseen.difference_update(neighbours)
            stack.extend(neighbours)

    segment_issue_counts = {key: 0 for key in by_id}
    for issue in issues:
        for key in issue["segment_ids"]:
            if key in segment_issue_counts:
                segment_issue_counts[key] += 1
    segment_results = [{
        "segment_id": key, "name": segment.get("name", "Unnamed segment"), "area": segment.get("area"),
        "has_location": bool(segment.get("has_location")),
        "has_centerline": bool(segment.get("geometry") and len(segment.get("geometry")) >= 2),
        "incoming_connections": incoming[key], "outgoing_connections": outgoing[key],
        "issue_count": segment_issue_counts[key], "status": "needs_attention" if segment_issue_counts[key] else "checked",
    } for key, segment in by_id.items()]
    errors = sum(1 for issue in issues if issue["severity"] == "error")
    warnings = sum(1 for issue in issues if issue["severity"] == "warning")
    return {
        "status": "needs_attention" if issues else "validated", "endpoint_tolerance_m": endpoint_tolerance_m,
        "summary": {
            "active_segments": len(by_id),
            "segments_with_map_location": sum(1 for item in by_id.values() if item.get("has_location")),
            "segments_with_centerline": sum(1 for item in by_id.values() if item.get("geometry") and len(item["geometry"]) >= 2),
            "active_connections": len(connections), "geometrically_verified_connections": valid_connections,
            "disconnected_connections": disconnected_connections, "isolated_segments": len(isolated),
            "weakly_connected_components": component_count, "errors": errors, "warnings": warnings, "issues": len(issues),
        },
        "segments": segment_results, "issues": issues,
        "method": "Directed endpoint validation: source LineString end to target LineString start; no geometry is inferred or modified.",
    }
