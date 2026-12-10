import json
import os
import time
from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path

import requests

from models import LOCAL_TIMEZONE, CourtAvailability, ScanResult, Slot, SlotIndex
from providers import PROVIDERS
from messenger_notification import (
    MessengerDeliveryUncertain,
    MessengerNotificationError,
    chat_url,
    send_messenger_notification,
)
from telegram_notification import (
    prepare_telegram_notification,
    send_telegram_notification,
)


def filter_slots(
    availability: list[CourtAvailability],
    courts: list[dict],
    date: str,
    duration: int,
    start_time_range: tuple[str, str],
) -> list[tuple[str, list[Slot]]]:
    slots_by_id = {
        court["id"]: []
        for court in courts
        if court["indoor"] and court["court_type"] == "double"
    }
    earliest, latest = start_time_range
    for resource in availability:
        selected = slots_by_id.get(resource["resource_id"])
        if selected is None:
            continue
        for slot in resource["slots"]:
            if slot["duration"] != duration:
                continue
            start = datetime.fromisoformat(
                f"{resource['start_date']}T{slot['start_time']}"
            )
            local = start.replace(tzinfo=timezone.utc).astimezone(LOCAL_TIMEZONE)
            start_time = local.strftime("%H:%M:%S")
            if local.date().isoformat() == date and earliest <= start_time <= latest:
                selected.append({**slot, "start_time": start_time})

    return [
        (court["name"], slots_by_id[court["id"]])
        for court in courts
        if slots_by_id.get(court["id"])
    ]


def search_and_filter(search_criteria: dict, clubs_data: dict) -> ScanResult:
    result = {}
    duration = search_criteria["duration"]
    for club_name in search_criteria["clubs"]:
        club = clubs_data[club_name]
        fetch_slots = PROVIDERS[club["provider"]]
        for date in search_criteria["dates"]:
            try:
                availability = fetch_slots(club["settings"], date, duration)
                slots = filter_slots(
                    availability,
                    club["courts"],
                    date,
                    duration,
                    search_criteria["start_time_range"],
                )
            except (requests.RequestException, ValueError, KeyError) as error:
                print(f"Błąd skanowania {club_name} ({date}): {error}")
                continue
            result.setdefault(club_name, {})[date] = slots
    return result


def index_slots(result: ScanResult) -> SlotIndex:
    indexed_slots = {}

    for club, dates in result.items():
        for date, courts in dates.items():
            for court_name, slots in courts:
                for slot in slots:
                    key = (
                        club,
                        date,
                        court_name,
                        slot["start_time"],
                        slot["duration"],
                    )
                    indexed_slots[key] = slot

    return indexed_slots


def find_new_slots(previous_slots: SlotIndex, current_slots: SlotIndex) -> ScanResult:
    result = {}

    for key, slot in current_slots.items():
        if key in previous_slots:
            continue

        club, date, court_name, _, _ = key
        courts = result.setdefault(club, {}).setdefault(date, {})
        courts.setdefault(court_name, []).append(slot)

    return {
        club: {date: list(courts.items()) for date, courts in dates.items()}
        for club, dates in result.items()
    }


def update_slot_snapshot(
    previous_slots: SlotIndex, current_slots: SlotIndex, scan_result: ScanResult
) -> SlotIndex:
    successful_scans = {
        (club, date) for club, dates in scan_result.items() for date in dates
    }
    snapshot = {
        key: slot
        for key, slot in previous_slots.items()
        if key[:2] not in successful_scans
    }
    snapshot.update(current_slots)
    return snapshot


def notification_senders(channels: dict[str, bool] | None = None) -> dict:
    available = {
        "telegram": send_telegram_notification,
        "messenger": send_messenger_notification,
    }
    if channels is None:
        channels = {
            name.strip(): True
            for name in os.getenv("NOTIFICATION_CHANNELS", "telegram").split(",")
        }
    if not isinstance(channels, dict) or any(
        name not in available or not isinstance(enabled, bool)
        for name, enabled in channels.items()
    ):
        raise ValueError("notification_channels wymaga nazw telegram/messenger i wartości true/false.")
    if channels.get("messenger", False):
        chat_url()
    return {name: available[name] for name, enabled in channels.items() if enabled}


def main(print_slots: bool = False):
    project_dir = Path(__file__).resolve().parent
    with open(project_dir / "config.json", encoding="utf-8") as config_file:
        search_criteria = json.load(config_file)

    senders = (
        {"print": print}
        if print_slots
        else notification_senders(search_criteria.get("notification_channels"))
    )
    previous_slots = {name: {} for name in senders}

    with open(project_dir / "data/clubs.json", encoding="utf-8") as file:
        clubs_data = json.load(file)

    while True:
        result = search_and_filter(search_criteria, clubs_data)
        current_slots = index_slots(result)
        for channel, send in senders.items():
            new_slots = find_new_slots(previous_slots[channel], current_slots)
            try:
                if new_slots:
                    notification = prepare_telegram_notification(mode="found", data=new_slots)
                    if print_slots:
                        send(notification)
                    else:
                        send(notification_text=notification)
            except (requests.RequestException, MessengerNotificationError) as error:
                print(f"Błąd powiadomienia ({channel}): {type(error).__name__}")
                if isinstance(error, MessengerNotificationError):
                    print(str(error))
                if isinstance(error, MessengerDeliveryUncertain):
                    previous_slots[channel] = update_slot_snapshot(
                        previous_slots[channel], current_slots, result
                    )
                    print("Alert z niepewnym potwierdzeniem został oznaczony jako zgłoszony.")
            else:
                previous_slots[channel] = update_slot_snapshot(
                    previous_slots[channel], current_slots, result
                )

        if print_slots:
            break
        scan_time = datetime.now().strftime("%H:%M:%S")
        print(f"Skan zakończony, {scan_time}")
        time.sleep(120)


if __name__ == "__main__":
    parser = ArgumentParser(description="Options")
    parser.add_argument(
        "--print",
        action="store_true",
        help="Print slots instead of sending notifications",
    )
    main(print_slots=parser.parse_args().print)
