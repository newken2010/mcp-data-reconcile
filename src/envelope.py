"""Shared response envelope + data-quality markers.

Every tool returns:
  data:        payload (list or dict)
  source:      "duckdb_local" | "degraded"
  dataQuality: "live" | "degraded"
  disclaimer:  always present — reconciliation only, not accounting advice
  asOf:        ISO timestamp of the run
  note:        optional caveats (e.g. files unreadable, keys missing)
"""
import datetime as dt


def envelope(data, source="duckdb_local", as_of=None, note=None):
    return {
        "data": data,
        "source": source,
        "dataQuality": "live" if source == "duckdb_local" else "degraded",
        "disclaimer": ("Reconciliation output only — matched/unmatched rows and "
                       "variances as computed from the files you supplied; "
                       "not accounting, tax or audit advice."),
        "asOf": as_of or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "note": note,
    }