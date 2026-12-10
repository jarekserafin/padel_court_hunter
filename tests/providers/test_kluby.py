import unittest
from unittest.mock import patch

from providers.kluby import fetch_slots, get_available_slots_from_html


PAGE = """
<div id="wynik"></div>
<div id="modal_czasu_rezerwacji">
    <a class="active" href="/toro-padel/dostepnosc?data_grafiku=2026-12-10&amp;czas_rezerwacji=3">
        1.5 godz.
    </a>
</div>
<script>
var dane_dostepnosci = {'klub': '569', 'dyscyplina': '4', 'czas_rezerwacji': '3'};
</script>
"""


class KlubyAvailabilityTests(unittest.TestCase):
    @patch("providers.kluby._get_html")
    def test_selected_day_and_bookable_courts_only(self, fetch):
        fetch.side_effect = [
            """<table class="table-grafik"><tr><td>
                <a class="btn-success" data-termin="1796884200">07:30</a>
                <a class="btn-success" data-termin="1796884200">07:30</a>
                <a class="disabled2" data-termin="1796886000">ZAJĘTE</a>
                <a class="btn-success" data-termin="1796970600">Piątek</a>
            </td></tr></table>""",
            """<table class="table-striped"><tr><td>
                <a class="btn btn-success" href="/toro-padel/dostepnosc/rezerwuj/2263/1796884200?czas_rezerwacji=3">Wybieram</a>
                <a class="btn btn-success disabled" href="/toro-padel/dostepnosc/rezerwuj/2264/1796884200">Wybieram</a>
                <a href="/toro-padel/dostepnosc/rezerwuj/2265/1796886000">08:00</a>
            </td></tr></table>""",
        ]
        self.assertEqual(
            get_available_slots_from_html(PAGE),
            [
                {
                    "resource_id": "2263",
                    "start_date": "2026-12-10",
                    "slots": [
                        {"start_time": "06:30:00", "duration": 90, "price": None}
                    ],
                }
            ],
        )
        self.assertEqual(fetch.call_args_list[0].args[2]["klub"], "569")
        self.assertEqual(
            fetch.call_args_list[1].args[2]["wybrany_termin"], "1796884200"
        )

    @patch("providers.kluby._get_html")
    def test_time_split_across_courts_is_unavailable(self, fetch):
        fetch.side_effect = [
            '<table class="table-grafik"><tr><td><a class="btn-success" '
            'data-termin="1796886000">08:00</a></td></tr></table>',
            '<div class="alert alert-warning">W wybranym terminie są wolne 1.5h, '
            "jednak na różnych obiektach!</div>".encode("utf-8"),
        ]
        self.assertEqual(get_available_slots_from_html(PAGE), [])

    @patch(
        "providers.kluby._get_html", return_value='<table class="table-grafik"></table>'
    )
    def test_empty_grid(self, fetch):
        self.assertEqual(get_available_slots_from_html(PAGE), [])
        fetch.assert_called_once()

    @patch("providers.kluby._get_html")
    def test_login_required_is_a_failed_scan(self, fetch):

        fetch.return_value = (
            '<div class="alert-warning">Grafik widoczny po zalogowaniu.</div>'
        )
        with self.assertRaisesRegex(ValueError, "po zalogowaniu"):
            fetch_slots(
                {"slug": "padlovnia", "dyscyplina": "4", "typ_obiektu": "551"},
                "2026-12-10",
                60,
            )
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[2]["czas_rezerwacji"], "2")
