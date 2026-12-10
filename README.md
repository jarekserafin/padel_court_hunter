# Get notified about available time slots

A tool for automating the search for available time slots on a padel court.

## Running the scanner

Install the dependencies with `python -m pip install -r requirements.txt`.
Run `python scaner.py --print` for one scan or `python scaner.py` for Telegram notifications every two minutes.

Select clubs, dates, duration in minutes and the Warsaw start-time range in `config.json`.
Each club in `data/clubs.json` specifies its provider (`playtomic` or `kluby`), connection settings and courts. The scanner selects indoor doubles courts. Kluby.org requires a public availability page.

Run the offline test suite from the project root with `python -m unittest`.
