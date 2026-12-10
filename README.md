# Get notified about available time slots

A tool for automating the search for available time slots on a padel court.

## Running the scanner

Install the dependencies with `python -m pip install -r requirements.txt`.
Run `python scaner.py --print` for one scan or `python scaner.py` for notifications every two minutes.

Select clubs, dates, duration in minutes and the Warsaw start-time range in `config.json`.
Enable channels with `true` and disable them with `false` in the same file:

```json
"notification_channels": {
    "telegram": true,
    "messenger": true
}
```

This setting takes priority over `NOTIFICATION_CHANNELS` in `.env`. Older configs
without `notification_channels` use that environment variable, defaulting to Telegram.
Each club in `data/clubs.json` specifies its provider (`playtomic` or `kluby`), connection settings and courts. The scanner selects indoor doubles courts. Kluby.org requires a public availability page.

Run the offline test suite from the project root with `python -m unittest`.

## Messenger group notifications

Messenger notifications use a dedicated account added to your existing group and
a persistent Chromium profile. Install the browser after installing requirements:

```sh
python -m playwright install chromium
```

Configure the conversation URL and account in `.env`:

```dotenv
MESSENGER_CHAT_URL=https://www.facebook.com/messages/e2ee/t/YOUR_THREAD_ID
MESSENGER_PROFILE_DIR=.messenger-profile
MESSENGER_HEADLESS=true
MESSENGER_LOGIN=
MESSENGER_PASSWORD=
MESSENGER_PIN=
```

Set `telegram` to `false` and `messenger` to `true` in `notification_channels` to
select Messenger alone. Relative profile paths resolve against the project directory.

Set `MESSENGER_LOGIN` and `MESSENGER_PASSWORD` to the dedicated account credentials.
The scanner signs in automatically when Facebook displays the login form and
reuses the saved session on subsequent runs.
Set `MESSENGER_PIN` to the encrypted chat history PIN to restore chats automatically
when Messenger requests it. This value is separate from the account password.

Run `python messenger_notification.py --login` to open a visible browser. The app
fills and submits the credentials and history PIN from `.env`. Complete any additional account
verification if prompted. You can also sign
in manually when the credentials are omitted. For manual verification, open the group
and press Enter in the terminal to save
the session and verify access. The profile stores the login session and encryption
state. Keep it private. The default profile directory is ignored by Git.

Run `python messenger_notification.py --check` to verify access without sending a
message. Then run `python scaner.py` for notifications every two minutes. Set
`MESSENGER_HEADLESS=false` to see the sending browser. Run login, check and scanning
one at a time because they share the profile. Use `--login` when Facebook requires
2FA, CAPTCHA or restoring encrypted chat history. Credentials are used only for the
normal Facebook login form and are kept in the Git-ignored `.env` file.

Each channel tracks announced slots independently during the run. The first scan
after a restart announces all matching slots. The sender waits for the conversation
history to load, a new outgoing message to appear in that history and its sent,
delivered or read status. The browser stays on the conversation during submission.
Errors before submission are retried on subsequent scans. If confirmation fails
after pressing Enter, the scanner logs an uncertain delivery and marks those slots
as announced for this run to prevent duplicate alerts. Such an alert may need a
manual check in Messenger. This unofficial integration may need adjustments when
Messenger changes its interface.
