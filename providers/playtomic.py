import requests

from models import CourtAvailability


AVAILABILITY_URL = "https://playtomic.com/api/clubs/availability"


def fetch_slots(settings: dict, date: str, duration: int) -> list[CourtAvailability]:
    """Playtomic returns all booking durations in one response."""
    response = requests.get(
        url=AVAILABILITY_URL,
        params={
            "tenant_id": settings["tenant_id"],
            "date": date,
            "sport_id": "PADEL",
        },
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/158.0.0.0 Safari/537.36"
            ),
            "Sec-Fetch-Dest": "empty",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        },
        timeout=10,
    )
    response.raise_for_status()
    return response.json()
