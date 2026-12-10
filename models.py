from typing import TypedDict
from zoneinfo import ZoneInfo


LOCAL_TIMEZONE = ZoneInfo("Europe/Warsaw")


class Slot(TypedDict):
    start_time: str
    duration: int
    price: str | None


class CourtAvailability(TypedDict):
    """Provider result. The date and the slot start times are in UTC."""

    resource_id: str
    start_date: str
    slots: list[Slot]


ScanResult = dict[str, dict[str, list[tuple[str, list[Slot]]]]]
SlotIndex = dict[tuple[str, str, str, str, int], Slot]
