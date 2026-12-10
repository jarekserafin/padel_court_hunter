import re
from datetime import datetime, timezone
from urllib.parse import parse_qs, urlsplit

import requests
from bs4 import BeautifulSoup

from models import CourtAvailability, LOCAL_TIMEZONE


BASE_URL = "https://kluby.org"
AJAX_URL = f"{BASE_URL}/klub/ajax"


def _get_html(session, url, params):
    response = session.get(
        url, params=params, headers={"User-Agent": "PadelCourtHunter/1.0"}, timeout=10
    )
    response.raise_for_status()
    return response.content


def _available_court_ids(html, timestamp):
    detail = BeautifulSoup(
        html, "html.parser", from_encoding="utf-8" if isinstance(html, bytes) else None
    )
    table = detail.select_one("table.table-striped")
    if table is None:
        warning = detail.select_one(".alert-warning")
        if warning and "na różnych obiektach" in warning.get_text(" ", strip=True):
            return []
        raise ValueError("Brak listy kortów w odpowiedzi Kluby.org")

    court_ids = []
    for link in table.select(
        "a.btn-success[href]:not(.disabled):not([aria-disabled=true])"
    ):
        path = urlsplit(link["href"]).path
        booking = re.search(r"/rezerwuj/(\d+)/(\d+)/?$", path)
        if booking and booking[2] == timestamp:
            court_ids.append(booking[1])
    return court_ids


def _page_settings(html):
    page = BeautifulSoup(html, "html.parser")
    if page.select_one("#wynik") is None:
        warning = page.select_one(".alert-warning")
        raise ValueError(
            warning.get_text(" ", strip=True)
            if warning
            else "Brak publicznego grafiku Kluby.org"
        )
    selection = page.select_one("#modal_czasu_rezerwacji a.active")
    if selection is None:
        raise ValueError("Brak wybranego czasu rezerwacji w HTML Kluby.org")
    selection_params = parse_qs(urlsplit(selection["href"]).query)
    local_date = selection_params["data_grafiku"][0]
    hours = selection.get_text(strip=True).split()[0].replace(",", ".")
    duration = int(float(hours) * 60)

    script = page.find("script", string=re.compile(r"var\s+dane_dostepnosci\s*="))
    params_block = (
        re.search(r"var\s+dane_dostepnosci\s*=\s*\{([^}]*)\}", script.string)
        if script
        else None
    )
    if not params_block:
        raise ValueError("Brak parametrów pobierania grafiku w HTML Kluby.org")
    params = dict(
        re.findall(r"['\"]([\w]+)['\"]\s*:\s*['\"]([^'\"]*)['\"]", params_block[1])
    )

    return params, local_date, duration


def _read_availability(
    html, session, expected_date=None, expected_duration=None
) -> list[CourtAvailability]:
    params, local_date, duration = _page_settings(html)
    if expected_date is not None and expected_date != local_date:
        raise ValueError(
            f"Kluby.org zwróciło grafik dla {local_date} zamiast {expected_date}"
        )
    if expected_duration is not None and expected_duration != duration:
        raise ValueError(
            f"Kluby.org nie udostępnia rezerwacji na {expected_duration} min"
        )
    grid_html = _get_html(
        session,
        f"{AJAX_URL}/dostepne_korty_wybrany_typ.php",
        {**params, "data_grafiku": local_date},
    )
    grid = BeautifulSoup(grid_html, "html.parser").select_one("table.table-grafik")
    if grid is None:
        raise ValueError("Brak tabeli terminów w odpowiedzi Kluby.org")

    timestamps = dict.fromkeys(
        link["data-termin"]
        for link in grid.select("a.btn-success[data-termin]:not(.disabled)")
    )
    courts = {}
    for timestamp in timestamps:
        start = datetime.fromtimestamp(int(timestamp), tz=timezone.utc)
        if start.astimezone(LOCAL_TIMEZONE).date().isoformat() != local_date:
            continue
        detail = _get_html(
            session,
            f"{AJAX_URL}/dostepne_korty_wybrany_typ_termin.php",
            {**params, "wybrany_termin": timestamp},
        )
        utc_date = start.date().isoformat()
        for court_id in _available_court_ids(detail, timestamp):
            court = courts.setdefault(
                (court_id, utc_date),
                {
                    "resource_id": court_id,
                    "start_date": utc_date,
                    "slots": [],
                },
            )
            court["slots"].append(
                {
                    "start_time": start.strftime("%H:%M:%S"),
                    "duration": duration,
                    "price": None,
                }
            )
    return list(courts.values())


def get_available_slots_from_html(html: str | bytes) -> list[CourtAvailability]:
    with requests.Session() as session:
        return _read_availability(html, session)


def get_available_slots(
    url_params: dict[str, str], *, expected_duration: int | None = None
) -> list[CourtAvailability]:
    params = {
        key: url_params[key]
        for key in ("data_grafiku", "dyscyplina", "typ_obiektu", "czas_rezerwacji")
    }
    with requests.Session() as session:
        html = _get_html(session, f"{BASE_URL}/{url_params['slug']}/dostepnosc", params)
        return _read_availability(
            html, session, params["data_grafiku"], expected_duration
        )


def fetch_slots(settings: dict, date: str, duration: int) -> list[CourtAvailability]:
    blocks, remainder = divmod(duration, 30)
    if remainder or blocks < 1:
        raise ValueError(
            f"Kluby.org wymaga czasu rezerwacji w blokach po 30 minut: {duration}"
        )
    return get_available_slots(
        {**settings, "data_grafiku": date, "czas_rezerwacji": str(blocks)},
        expected_duration=duration,
    )
