# UrbanFlow Lagos Pilot: Field Validation Protocol

## Purpose and limits

This is a proposed operational procedure for validating a first connected Lagos corridor. It is not evidence that a corridor, camera, GPS feed, agency permission or road dataset is already available. The pilot owner and relevant Lagos authorities must approve the corridor, collection plan, thresholds and data-controller responsibilities before field collection begins.

The objective is to determine whether road topology, traffic counts, speed observations, incidents and route estimates are sufficiently accurate and timely for a controlled operational pilot. Do not use this process to issue penalties or make automated enforcement decisions.

## 1. Corridor commissioning

Before enabling live use, record:
- Corridor name, approved boundary, participating agency and operational owner.
- Start/end locations, survey dates and local time zone (Africa/Lagos, UTC+01:00).
- Active segment IDs, names, direction, road class and representative coordinates.
- Authoritative centerline source, source date, licence/permission and import operator.
- Directed road connections, junction movements and verified turn restrictions.
- Camera/device IDs, installation location, field-of-view review, device owner and credential status.
- Free-flow speed calibration source and approval, where speed-based congestion is enabled.

Run the road-network topology validation endpoint and resolve all errors. Review warnings individually. Confirm one-way direction, legal turns, closures, ramps, service roads and junction access in the field or against authoritative agency records. A geometrically close endpoint is not proof of a legal connection.

## 2. Manual traffic-count reference observations

Use trained observers at safe, approved observation locations. Do not stand in carriageways or obstruct traffic. Use fixed 15-minute intervals and record direction separately. Record counts for cars, motorcycles, buses and trucks; record other classes in notes rather than silently forcing them into a class.

Use the CSV template at `templates/pilot_observation_log.csv`. Each row represents one site, one direction and one interval. Use a non-identifying observer/station code, not a person's name or phone number. Record timestamps with an explicit UTC offset, e.g. `2026-12-14T08:00:00+01:00`. Mark weather and unusual conditions. Keep manual counts as a separate reference dataset; do not inject them into live device observations unless the source type and ingestion method explicitly preserve their provenance.

Plan representative weekday observations across agreed morning peak, midday and evening peak windows, plus any weekend period relevant to the corridor. The pilot owner must set sample days and acceptance thresholds before collection. Repeat a sample of intervals with a second observer to estimate manual-count disagreement.

## 3. Sensor and GPS validation

For each device, verify:
- Correct segment and travel direction; timestamp and clock synchronization.
- Device identity, credential, heartbeat, last-seen status and network stability.
- Observation source and method; no duplicate retries counted as new traffic.
- Missing intervals, delayed uploads, out-of-order events and implausible values.
- Camera placement and field of view against the intended count line; no blind spot or adjacent-road contamination.

For camera-derived counts, compare matched 15-minute direction/class totals with manual reference counts. Preserve comparison outcomes and note weather, occlusion, queue spillback and roadworks. Do not store video as part of this protocol. The current vision worker samples bounded sessions and does not provide continuous recording.

For speed validation, use approved probe measurements or an independently approved measurement method. Do not ask observers to estimate speed visually. Separate measured speeds from calibrated fallback speeds. Do not enable speed-based congestion status until reference speed calibration and minimum evidence requirements have been reviewed.

## 4. Incidents and route checks

Have an authorised operator record independently confirmed incidents with observed time, location, type, severity, source and confidence. Compare system reports with the agency's verified incident log. A public report or model output is an alert for human review, not proof of an offence or a verified incident.

For route checks, choose origin/destination pairs within the commissioned corridor. Have an authorised driver or agency team compare route legality, actual traversability, closure handling and observed journey duration at agreed times. Record whether route geometry follows the actual carriageway and whether movement restrictions are correct. Do not describe the current planner as turn-by-turn navigation or a guaranteed live ETA.

## 5. Analysis and acceptance

For every sensor/site/direction/time window, calculate:
- Absolute count error and signed bias against manual counts.
- Percentage error only where the reference count is non-zero and sufficiently large; report low-volume cases separately.
- Data completeness, duplicate rate, delayed-arrival rate and device uptime.
- Speed error against independently measured samples, with measured and fallback values separated.
- Incident detection/reporting delay and false/unconfirmed reports.
- Route legality findings and observed-versus-estimated journey-time error.

Before collecting data, the pilot owner and agency stakeholders must write down acceptance thresholds for count error, completeness, uptime, speed error, incident latency and route correctness. Do not tune thresholds after seeing results without recording a formal change. Averages must not hide poor performance at a specific site, direction, vehicle class or time period.

A corridor is ready for a controlled operational pilot only when:
1. No unresolved topology errors affect the routes being tested.
2. Every live device has a named organisational owner, approved placement and working credential.
3. Reference observations cover the agreed periods and have been independently reviewed.
4. Accuracy and availability meet the pre-agreed thresholds, with limitations documented.
5. Speed calibration is approved before speed-based congestion is enabled.
6. Operators are trained; access roles, audit review and incident escalation are tested.
7. Privacy notice, lawful basis, DPIA where required, retention schedule, camera signage and data-controller/processor responsibilities are approved.
8. The system has a tested backup and restore procedure and an incident-response contact.

If a gate fails, label the affected metric unavailable or limited, correct the source, and repeat the relevant test. Never fill gaps with synthetic observations or silently treat fallback values as measured values.

## 6. Privacy and safety

Do not collect number plates, face identities, personal phone numbers or persistent vehicle identifiers for this validation exercise. Use temporary, site-local reference codes only where needed. Restrict access to raw operational data, retain only what the approved purpose requires, and apply the Nigeria Data Protection Act 2023 and the organisation's approved DPIA/retention policy. Human review is mandatory for incident and enforcement workflows.
