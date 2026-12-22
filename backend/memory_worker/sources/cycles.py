from datetime import datetime, timedelta


# Gli archivi crescono per sempre: dopo il primo giro completo si rileggono solo
# gli eventi recenti. Il margine copre archiviazioni arrivate in ritardo.
EVENT_SCAN_OVERLAP = timedelta(days=7)


def event_scan_start(watermark: dict, activation_epoch: datetime) -> datetime:
    """Primo istante da rileggere; resta fermo finche il giro non e completo."""
    last_cycle = watermark.get("last_complete_cycle_started_at")
    if not isinstance(last_cycle, datetime):
        return activation_epoch
    return max(activation_epoch, last_cycle - EVENT_SCAN_OVERLAP)


def cycle_watermark_fields(
    watermark: dict,
    *,
    cycle_complete: bool,
    captured_at: datetime,
) -> dict:
    started_at = captured_at
    if watermark.get("cycle_complete") is False:
        started_at = watermark.get("cycle_started_at") or captured_at
    return {
        "cycle_complete": cycle_complete,
        "cycle_started_at": started_at,
        "cycle_completed_at": captured_at if cycle_complete else None,
        "last_complete_cycle_started_at": (
            started_at
            if cycle_complete
            else watermark.get("last_complete_cycle_started_at")
        ),
    }
