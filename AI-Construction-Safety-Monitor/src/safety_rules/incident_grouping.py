"""Group repeated video incident candidates of one tracked worker (M10, approved policy).

Input is the incident list of ONE evaluation (safety_rules.ppe_rules.evaluate_report on one
video job's results); this function never sees two jobs or two sources at once, so nothing
can be grouped across them. The rules engine itself is unchanged.

Policy:
- key: (dedup_person_id, ppe_type). dedup_person_id is the rules' track ID: the only verified
  worker identity, valid within one unbroken track. person_id (detector order) is never used.
- window: fixed, GROUPING_WINDOW_SECONDS measured from the group's FIRST occurrence, inclusive
  (t - t_first <= 5.00 s joins). Later occurrences never extend the window; the first
  candidate outside it starts a new group and becomes that group's anchor.
- a candidate without a valid integer track ID is never grouped (kept as its own incident).
- a candidate earlier than its group's anchor (non-increasing time) is never grouped.
- the kept incident is the first occurrence, returned unchanged (timestamp, frame, boxes,
  evidence). Grouped candidates are dropped from storage and reported in `grouped`.

This is post-processing of finished results: it does not delay inference or playback.
"""
GROUPING_WINDOW_SECONDS = 5.0
_TOLERANCE = 1e-6  # float timestamps (frame_index / fps); far below one frame interval


def valid_track_id(value):
    return isinstance(value, int) and not isinstance(value, bool)


def group_incidents(incidents, window=GROUPING_WINDOW_SECONDS):
    """Return {"incidents": kept first occurrences (input order), "grouped": [...]}.

    grouped[i] = {"kept_index", "index", "dedup_person_id", "ppe_type", "first_frame_index",
    "first_timestamp_seconds", "frame_index", "timestamp_seconds", "seconds_after_first"};
    the indices refer to the input list. Inputs are not modified.
    """
    if not (isinstance(window, (int, float)) and window >= 0):
        raise ValueError("The grouping window must be a non-negative number of seconds")
    anchors = {}  # (track, type) -> (input index, incident) of the open group's first occurrence
    kept, grouped = [], []
    for index, incident in enumerate(incidents):
        track = incident.get("dedup_person_id")
        if not valid_track_id(track):
            kept.append(incident)
            continue
        key = (track, incident.get("ppe_type"))
        anchor = anchors.get(key)
        if anchor is not None:
            first_index, first = anchor
            elapsed = float(incident["timestamp_seconds"]) - float(first["timestamp_seconds"])
            if 0 <= elapsed <= window + _TOLERANCE:
                grouped.append({"kept_index": first_index, "index": index, "dedup_person_id": track,
                                "ppe_type": key[1], "first_frame_index": first["frame_index"],
                                "first_timestamp_seconds": first["timestamp_seconds"],
                                "frame_index": incident["frame_index"],
                                "timestamp_seconds": incident["timestamp_seconds"],
                                "seconds_after_first": round(elapsed, 6)})
                continue
        anchors[key] = (index, incident)
        kept.append(incident)
    return {"incidents": kept, "grouped": grouped}
