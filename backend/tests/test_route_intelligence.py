from app.route_intelligence import haversine_km, plan_route_options


def speeds(ids, speed=40, source="measured"):
    return {key: {"speed_kph": speed, "source": source, "observed_at": None} for key in ids}


def test_haversine_distance_is_zero_for_same_point():
    assert haversine_km(6.5, 3.3, 6.5, 3.3) == 0


def test_shortest_route_uses_travel_time_not_only_distance():
    edges = [
        {"id": "slow", "from": "a", "to": "b", "distance_km": 2},
        {"id": "fast1", "from": "a", "to": "c", "distance_km": 3},
        {"id": "fast2", "from": "c", "to": "b", "distance_km": 3},
    ]
    inputs = speeds(["a", "b", "c"])
    inputs["a"]["speed_kph"] = 10
    inputs["b"]["speed_kph"] = 10
    inputs["c"]["speed_kph"] = 80
    result = plan_route_options("a", "b", edges, inputs, set(), {}, alternatives=2)
    assert result["routes"][0]["segments"][-1]["segment_id"] == "b"
    assert result["routes"][0]["estimated_minutes"] > 0


def test_reported_closure_blocks_affected_segment():
    edges = [{"id": "ab", "from": "a", "to": "b", "distance_km": 1}]
    result = plan_route_options("a", "b", edges, speeds(["a", "b"]), {"b"}, {})
    assert result["routes"] == []
    assert "closure" in result["reason"]


def test_unmeasured_uncalibrated_segments_are_not_assumed_to_have_speed():
    edges = [{"id": "ab", "from": "a", "to": "b", "distance_km": 1}]
    result = plan_route_options("a", "b", edges, speeds(["a"]), set(), {})
    assert result["routes"] == []
    assert "No connected route" in result["reason"]


def test_alternative_route_avoids_primary_edge():
    edges = [
        {"id": "ab", "from": "a", "to": "b", "distance_km": 1},
        {"id": "bd", "from": "b", "to": "d", "distance_km": 1},
        {"id": "ac", "from": "a", "to": "c", "distance_km": 1.5},
        {"id": "cd", "from": "c", "to": "d", "distance_km": 1.5},
    ]
    result = plan_route_options("a", "d", edges, speeds(["a", "b", "c", "d"]), set(), {}, alternatives=3)
    assert len(result["routes"]) == 2
    assert result["routes"][0]["segments"] != result["routes"][1]["segments"]


def test_incidents_are_returned_as_warnings_without_fake_delay():
    edges = [{"id": "ab", "from": "a", "to": "b", "distance_km": 1}]
    incidents = {"b": [{"title": "Flooding reported", "severity": "high"}]}
    result = plan_route_options("a", "b", edges, speeds(["a", "b"]), set(), incidents)
    assert result["routes"][0]["warnings"] == ["Active incident: Flooding reported (high)"]


def test_route_geometry_payload_coordinates_are_geojson_order_and_wgs84():
    from app.main import SegmentGeometryUpdate
    payload = SegmentGeometryUpdate(coordinates=[(3.379, 6.524), (3.38, 6.525)])
    assert payload.coordinates[0] == (3.379, 6.524)


def test_route_geometry_rejects_out_of_range_coordinates():
    import pytest
    from pydantic import ValidationError
    from app.main import SegmentGeometryUpdate
    with pytest.raises(ValidationError):
        SegmentGeometryUpdate(coordinates=[(3.379, 6.524), (200, 6.525)])


def test_route_geometry_requires_two_distinct_vertices():
    import pytest
    from pydantic import ValidationError
    from app.main import SegmentGeometryUpdate
    with pytest.raises(ValidationError):
        SegmentGeometryUpdate(coordinates=[(3.379, 6.524), (3.379, 6.524)])


def test_classifies_left_and_right_turns_from_signed_bearings():
    from app.route_intelligence import classify_turn
    assert classify_turn(0, 90)["type"] == "right"
    assert classify_turn(90, 0)["type"] == "left"
    assert classify_turn(0, 5)["type"] == "straight"


def test_maneuver_requires_connected_directional_centerlines():
    from app.route_intelligence import build_route_maneuvers
    geometries = {"a": [(3.0, 6.0), (3.001, 6.0)],
                  "b": [(3.001, 6.0), (3.001, 6.001)],
                  "c": [(3.01, 6.01), (3.011, 6.01)]}
    distances = {("a", "b"): 0.5, ("b", "c"): 0.6}
    result = build_route_maneuvers(["a", "b", "c"], geometries, distances)
    assert len(result) == 1
    assert result[0]["type"] == "left"
    assert result[0]["from_segment_id"] == "a"
    assert result[0]["to_segment_id"] == "b"
    assert result[0]["distance_from_route_start_km"] == 0.5


def test_maneuver_is_not_invented_for_missing_or_disconnected_geometry():
    from app.route_intelligence import build_route_maneuvers
    assert build_route_maneuvers(["a", "b"], {"a": [(3, 6), (3.001, 6)]},
                                 {("a", "b"): 0.5}) == []
    assert build_route_maneuvers(
        ["a", "b"],
        {"a": [(3, 6), (3.001, 6)], "b": [(3.01, 6.01), (3.01, 6.011)]},
        {("a", "b"): 0.5}) == []


def test_topology_validation_accepts_connected_directed_centerlines():
    from app.route_intelligence import validate_road_network_topology
    result = validate_road_network_topology([
        {"id": "a", "name": "A", "has_location": True, "geometry": [(3.0, 6.0), (3.001, 6.0)]},
        {"id": "b", "name": "B", "has_location": True, "geometry": [(3.001, 6.0), (3.001, 6.001)]},
    ], [{"id": "ab", "from": "a", "to": "b"}])
    assert result["summary"]["geometrically_verified_connections"] == 1
    assert result["summary"]["errors"] == 0
    assert result["issues"] == []


def test_topology_validation_flags_likely_reversed_centerline():
    from app.route_intelligence import validate_road_network_topology
    result = validate_road_network_topology([
        {"id": "a", "name": "A", "has_location": True, "geometry": [(3.0, 6.0), (3.001, 6.0)]},
        {"id": "b", "name": "B", "has_location": True, "geometry": [(3.002, 6.0), (3.001, 6.0)]},
    ], [{"id": "ab", "from": "a", "to": "b"}])
    assert result["issues"][0]["code"] == "possible_centerline_direction_mismatch"
    assert result["summary"]["disconnected_connections"] == 1


def test_topology_validation_reports_missing_geometry_and_isolated_segments():
    from app.route_intelligence import validate_road_network_topology
    result = validate_road_network_topology([
        {"id": "a", "name": "A", "has_location": True, "geometry": None},
        {"id": "b", "name": "B", "has_location": False, "geometry": None},
    ], [])
    codes = {item["code"] for item in result["issues"]}
    assert {"missing_centerline", "missing_map_location", "isolated_segment"} <= codes
    assert result["summary"]["weakly_connected_components"] == 2


def test_topology_validation_rejects_junction_beyond_tolerance():
    from app.route_intelligence import validate_road_network_topology
    result = validate_road_network_topology([
        {"id": "a", "name": "A", "has_location": True, "geometry": [(3.0, 6.0), (3.001, 6.0)]},
        {"id": "b", "name": "B", "has_location": True, "geometry": [(3.002, 6.0), (3.003, 6.0)]},
    ], [{"id": "ab", "from": "a", "to": "b"}])
    assert result["summary"]["disconnected_connections"] == 1
    assert result["issues"][0]["code"] == "disconnected_junction"



def test_bulk_geometry_import_accepts_geojson_order_and_multiple_segments():
    from app.main import SegmentGeometryBulkImport
    from uuid import uuid4
    first, second = uuid4(), uuid4()
    payload = SegmentGeometryBulkImport(features=[
        {"segment_id": first, "coordinates": [[3.379, 6.524], [3.380, 6.525]]},
        {"segment_id": second, "coordinates": [[3.381, 6.526], [3.382, 6.527]]},
    ])
    assert len(payload.features) == 2
    assert payload.features[0].coordinates[0] == (3.379, 6.524)


def test_bulk_geometry_import_rejects_duplicate_segment_ids():
    import pytest
    from pydantic import ValidationError
    from app.main import SegmentGeometryBulkImport
    from uuid import uuid4
    segment_id = uuid4()
    with pytest.raises(ValidationError):
        SegmentGeometryBulkImport(features=[
            {"segment_id": segment_id, "coordinates": [[3.0, 6.0], [3.1, 6.1]]},
            {"segment_id": segment_id, "coordinates": [[3.2, 6.2], [3.3, 6.3]]},
        ])


def test_bulk_geometry_import_limits_batch_size_and_rejects_invalid_wgs84():
    import pytest
    from pydantic import ValidationError
    from app.main import SegmentGeometryBulkImport
    from uuid import uuid4
    with pytest.raises(ValidationError):
        SegmentGeometryBulkImport(features=[
            {"segment_id": uuid4(), "coordinates": [[3.0, 6.0], [181.0, 6.1]]}
        ])
    with pytest.raises(ValidationError):
        SegmentGeometryBulkImport(features=[
            {"segment_id": uuid4(), "coordinates": [[3.0, 6.0], [3.1, 6.1]]}
            for _ in range(201)
        ])


def test_route_planner_avoids_explicitly_prohibited_turn():
    from app.route_intelligence import plan_route_options
    edges = [
        {"id": "ab", "from": "a", "to": "b", "distance_km": 1},
        {"id": "bc", "from": "b", "to": "c", "distance_km": 1},
        {"id": "bd", "from": "b", "to": "d", "distance_km": 1},
        {"id": "ce", "from": "c", "to": "e", "distance_km": 1},
        {"id": "de", "from": "d", "to": "e", "distance_km": 1},
    ]
    speeds = {key: {"speed_kph": 60, "source": "calibrated_fallback"}
              for key in ["a", "b", "c", "d", "e"]}
    rules = [{"incoming_connection_id": "ab", "outgoing_connection_id": "bc",
              "restriction_type": "prohibited"}]
    result = plan_route_options("a", "e", edges, speeds, set(), {}, alternatives=1,
                                turn_restrictions=rules)
    assert result["routes"][0]["segments"][0]["segment_id"] == "a"
    assert [item["segment_id"] for item in result["routes"][0]["segments"]] == ["a", "b", "d", "e"]


def test_only_turn_rule_allows_listed_movement_and_blocks_other_exit():
    from app.route_intelligence import plan_route_options
    edges = [
        {"id": "ab", "from": "a", "to": "b", "distance_km": 1},
        {"id": "bc", "from": "b", "to": "c", "distance_km": 1},
        {"id": "bd", "from": "b", "to": "d", "distance_km": 1},
        {"id": "ce", "from": "c", "to": "e", "distance_km": 1},
        {"id": "de", "from": "d", "to": "e", "distance_km": 1},
    ]
    speeds = {key: {"speed_kph": 60, "source": "calibrated_fallback"}
              for key in ["a", "b", "c", "d", "e"]}
    rules = [{"incoming_connection_id": "ab", "outgoing_connection_id": "bc",
              "restriction_type": "only"}]
    result = plan_route_options("a", "e", edges, speeds, set(), {}, alternatives=1,
                                turn_restrictions=rules)
    assert [item["segment_id"] for item in result["routes"][0]["segments"]] == ["a", "b", "c", "e"]


def test_prohibited_turn_can_make_destination_unreachable():
    from app.route_intelligence import plan_route_options
    edges = [
        {"id": "ab", "from": "a", "to": "b", "distance_km": 1},
        {"id": "bc", "from": "b", "to": "c", "distance_km": 1},
    ]
    speeds = {key: {"speed_kph": 40, "source": "calibrated_fallback"} for key in ["a", "b", "c"]}
    rules = [{"incoming_connection_id": "ab", "outgoing_connection_id": "bc",
              "restriction_type": "prohibited"}]
    result = plan_route_options("a", "c", edges, speeds, set(), {}, alternatives=1,
                                turn_restrictions=rules)
    assert result["routes"] == []
    assert "No connected route" in result["reason"]
