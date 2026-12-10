import unittest
from unittest.mock import patch

import requests

from providers.playtomic import AVAILABILITY_URL, fetch_slots


class PlaytomicTests(unittest.TestCase):
    @patch("providers.playtomic.requests.get")
    def test_requests_padel_for_club_and_date_and_returns_utc_availability(self, get):
        availability = [
            {
                "resource_id": "court-id",
                "start_date": "2026-12-10",
                "slots": [
                    {"start_time": "16:00:00", "duration": 90, "price": "240 PLN"}
                ],
            }
        ]
        get.return_value.json.return_value = availability
        result = fetch_slots({"tenant_id": "club-id"}, "2026-12-10", 90)
        self.assertEqual(result, availability)
        self.assertEqual(get.call_args.kwargs["url"], AVAILABILITY_URL)
        self.assertEqual(
            get.call_args.kwargs["params"],
            {
                "tenant_id": "club-id",
                "date": "2026-12-10",
                "sport_id": "PADEL",
            },
        )

    @patch("providers.playtomic.requests.get")
    def test_http_failure_propagates(self, get):
        get.return_value.raise_for_status.side_effect = requests.HTTPError()
        with self.assertRaises(requests.HTTPError):
            fetch_slots({"tenant_id": "club-id"}, "2026-12-10", 90)
        get.return_value.json.assert_not_called()
