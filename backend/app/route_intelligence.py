"""Explainable route planning over a directed, operator-configured road graph."""
from heapq import heappop, heappush
from math import asin, cos, radians, sin, sqrt


def haversine_km(lat1, lon1, lat2, lon2):
    radius = 6371.0088
    d_lat, d_lon = radians(lat2 - lat1), radians(lon2 - lon1)
    value = sin(d_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(d_lon / 2) ** 2
    return 2 * radius * asin(sqrt(value))


def _shortest_path(origin, destination, edges, speed_inputs, closed_segments, banned_edges):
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
    queue = [(0.0, origin, [origin], [])]
    best = {origin: 0.0}
    while queue:
        cost, node, path, used_edges = heappop(queue)
        if cost != best.get(node):
            continue
        if node == destination:
            return {"cost": cost, "path": path, "edges": used_edges}
        for target, edge_id, distance, minutes in adjacency.get(node, []):
            next_cost = cost + minutes
            if next_cost < best.get(target, float("inf")):
                best[target] = next_cost
                heappush(queue, (next_cost, target, path + [target],
                                 used_edges + [{"id": edge_id, "distance_km": distance, "minutes": minutes}]))
    return None


def plan_route_options(origin, destination, edges, speed_inputs, closed_segments,
                       incident_by_segment, alternatives=3):
    if origin in closed_segments:
        return {"routes": [], "reason": "The snapped origin segment has an active reported road closure."}
    if destination in closed_segments:
        return {"routes": [], "reason": "The snapped destination segment has an active reported road closure."}
    primary = _shortest_path(origin, destination, edges, speed_inputs, closed_segments, set())
    if primary is None:
        return {"routes": [], "reason": "No connected route can be calculated. Check road connections, closures and speed calibration."}
    candidates = [primary]
    if alternatives > 1:
        for edge in primary["edges"]:
            candidate = _shortest_path(origin, destination, edges, speed_inputs,
                                       closed_segments, {edge["id"]})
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
