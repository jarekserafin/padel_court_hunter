import json
import unittest
from unittest.mock import Mock, mock_open, patch

import scaner
from messenger_notification import (
    LOGIN_SELECTOR,
    MessengerNotificationError,
    MessengerDeliveryUncertain,
    browser_error_details,
    log_in_if_needed,
    open_chat,
    send_messenger_notification,
    unlock_history_if_needed,
    validate_chat_url,
)


class MessengerNotificationTests(unittest.TestCase):
    def test_config_channels_override_environment(self):
        with (
            patch.dict("os.environ", NOTIFICATION_CHANNELS="messenger", MESSENGER_CHAT_URL=""),
            patch("scaner.chat_url") as validate_url,
        ):
            senders = scaner.notification_senders({"telegram": True, "messenger": False})
        self.assertEqual(senders, {"telegram": scaner.send_telegram_notification})
        validate_url.assert_not_called()

    def test_both_channels_can_be_enabled_or_disabled(self):
        with patch("scaner.chat_url"):
            self.assertEqual(
                set(scaner.notification_senders({"telegram": True, "messenger": True})),
                {"telegram", "messenger"},
            )
            self.assertEqual(
                scaner.notification_senders({"telegram": False, "messenger": False}), {}
            )

    def test_channel_flags_require_booleans(self):
        for channels in ({"messenger": "false"}, {"telegram": 1}, {"unknown": True}, []):
            with self.subTest(channels=channels), self.assertRaises(ValueError):
                scaner.notification_senders(channels)

    def test_scanner_uses_channel_flags_from_config(self):
        config = {"notification_channels": {"telegram": False, "messenger": True}}
        with (
            patch("builtins.open", mock_open(read_data=json.dumps(config))),
            patch("builtins.print"),
            patch("scaner.notification_senders", return_value={}) as senders,
            patch("scaner.search_and_filter", return_value={}),
            patch("scaner.time.sleep", side_effect=StopIteration),
        ):
            with self.assertRaises(StopIteration):
                scaner.main()
        senders.assert_called_once_with(config["notification_channels"])

    def test_browser_diagnostics_hide_credentials(self):
        with patch.dict("os.environ", MESSENGER_LOGIN="test-login", MESSENGER_PASSWORD="test-password", MESSENGER_PIN="123456"):
            details = browser_error_details(RuntimeError("test-login test-password 123456"))
        self.assertEqual(details, "[ukryte] [ukryte] [ukryte]")

    def test_confirmation_handles_messenger_line_breaks(self):
        page = Mock()
        page.get_by_role.return_value.get_by_role.return_value.filter.return_value.count.return_value = 0
        with (
            patch("messenger_notification.messenger_page") as browser,
            patch("messenger_notification.open_chat"),
            patch("playwright.sync_api.expect"),
            patch.dict("os.environ", MESSENGER_CHAT_URL="https://www.facebook.com/messages/e2ee/t/123"),
        ):
            browser.return_value.__enter__.return_value = page
            send_messenger_notification("Znaleziono nowe terminy:\n\nKlub:\n  Kort 1\n 18:00")
        pattern = page.get_by_text.call_args.args[0]
        self.assertIsNotNone(pattern.search("Znaleziono nowe terminy:Klub:Kort 118:00"))
        self.assertIsNotNone(pattern.search("Znaleziono nowe terminy: Klub: Kort 1 18:00"))
        self.assertIsNone(pattern.search("Znaleziono nowe terminy: Inny klub 19:00"))
        page.get_by_role.assert_called_with("log")
        page.reload.assert_not_called()

    def test_failure_after_submission_reports_stage(self):
        from playwright.sync_api import TimeoutError

        page = Mock()
        page.get_by_role.return_value.get_by_role.return_value.filter.return_value.count.return_value = 0
        composer = Mock()
        composer.press.side_effect = TimeoutError("keyboard timeout")
        with (
            patch("messenger_notification.messenger_page") as browser,
            patch("messenger_notification.open_chat", return_value=composer),
            patch("playwright.sync_api.expect"),
            patch.dict("os.environ", MESSENGER_CHAT_URL="https://www.facebook.com/messages/e2ee/t/123"),
        ):
            browser.return_value.__enter__.return_value = page
            with self.assertRaises(MessengerDeliveryUncertain) as raised:
                send_messenger_notification("Test powiadomienia")
        self.assertIn("wysyłanie wiadomości", str(raised.exception))
        self.assertIn("Wiadomość mogła zostać wysłana", str(raised.exception))
        self.assertIn("keyboard timeout", str(raised.exception))

    def test_uncertain_delivery_does_not_repeat_the_same_slots(self):
        slot = {"start_time": "18:00:00", "duration": 90, "price": "270 PLN"}
        result = {"Klub": {"2026-12-16": [("Kort 1", [slot])]}}
        new_result = {"Klub": {"2026-12-16": [("Kort 1", [slot, {**slot, "start_time": "19:00:00"}])]}}
        messenger = Mock(side_effect=[MessengerDeliveryUncertain("unknown"), None])
        with (
            patch("builtins.open", mock_open(read_data="{}")),
            patch("builtins.print"),
            patch("scaner.notification_senders", return_value={"messenger": messenger}),
            patch("scaner.search_and_filter", side_effect=[result, result, new_result]),
            patch("scaner.time.sleep", side_effect=[None, None, StopIteration]),
        ):
            with self.assertRaises(StopIteration):
                scaner.main()
        self.assertEqual(messenger.call_count, 2)
        self.assertIn("19:00:00", messenger.call_args.kwargs["notification_text"])
        self.assertNotIn("18:00:00", messenger.call_args.kwargs["notification_text"])

    def test_supports_encrypted_group_links_and_removes_tracking(self):
        url = "https://www.facebook.com/messages/e2ee/t/2181046775849337"
        self.assertEqual(validate_chat_url(url + "?source=chat#latest"), url)
        self.assertEqual(
            validate_chat_url("https://www.messenger.com/e2ee/t/123/"),
            "https://www.messenger.com/e2ee/t/123",
        )

    def test_rejects_non_conversation_links(self):
        for url in (
            "", "https://www.facebook.com/messages/", "https://example.com/t/123",
            "http://www.messenger.com/t/123", "https://www.messenger.com:9000/t/123",
            "https://user:password@www.messenger.com/t/123",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                validate_chat_url(url)

    def test_redirect_to_another_chat_stops_sending(self):
        page = Mock(url="https://www.facebook.com/messages/e2ee/t/456")
        with (
            patch("messenger_notification.log_in_if_needed"),
            patch("messenger_notification.unlock_history_if_needed"),
            self.assertRaises(MessengerNotificationError),
        ):
            open_chat(page, "https://www.facebook.com/messages/e2ee/t/123")

    def test_history_pin_is_submitted_when_requested(self):
        page = Mock(url="https://www.facebook.com/messages/e2ee/t/123")
        with patch.dict("os.environ", MESSENGER_PIN="123456"):
            unlock_history_if_needed(page)
        page.get_by_label.return_value.fill.assert_called_once_with("123456")
        page.get_by_label.return_value.wait_for.assert_called_once_with(state="hidden")

    def test_unlocked_history_does_not_submit_pin(self):
        page = Mock(url="https://www.facebook.com/messages/e2ee/t/123")
        page.get_by_label.return_value.is_visible.return_value = False
        unlock_history_if_needed(page)
        page.get_by_label.return_value.fill.assert_not_called()

    def test_missing_history_pin_requires_manual_unlock(self):
        page = Mock(url="https://www.facebook.com/messages/e2ee/t/123")
        with patch.dict("os.environ", MESSENGER_PIN=""), self.assertRaises(MessengerNotificationError):
            unlock_history_if_needed(page)
        page.get_by_label.return_value.fill.assert_not_called()

    def test_rejected_history_pin_error_does_not_contain_secret(self):
        from playwright.sync_api import TimeoutError

        page = Mock(url="https://www.facebook.com/messages/e2ee/t/123")
        page.get_by_label.return_value.wait_for.side_effect = TimeoutError("123456")
        with patch.dict("os.environ", MESSENGER_PIN="123456"):
            with self.assertRaises(MessengerNotificationError) as raised:
                unlock_history_if_needed(page)
        self.assertNotIn("123456", str(raised.exception))
        self.assertTrue(raised.exception.__suppress_context__)

    def test_history_pin_is_not_entered_on_another_website(self):
        page = Mock(url="https://example.com/")
        with self.assertRaises(MessengerNotificationError):
            unlock_history_if_needed(page)
        page.get_by_label.return_value.fill.assert_not_called()

    def test_existing_session_does_not_submit_credentials(self):
        page = Mock(url="https://www.facebook.com/messages/e2ee/t/123")
        page.locator.return_value.is_visible.return_value = False
        log_in_if_needed(page, page.url)
        page.locator.return_value.fill.assert_not_called()
        page.locator.return_value.click.assert_not_called()

    def test_login_uses_credentials_and_returns_to_group(self):
        page = Mock(url="https://www.facebook.com/login/")
        page.get_by_role.return_value.is_visible.return_value = False
        login = Mock()
        password = Mock()
        locators = {
            LOGIN_SELECTOR: login,
            'input[name="pass"]': password,
        }
        page.locator.side_effect = lambda selector: locators.get(selector, Mock())
        url = "https://www.facebook.com/messages/e2ee/t/123"
        with patch.dict("os.environ", MESSENGER_LOGIN="test-login", MESSENGER_PASSWORD="test-password"):
            log_in_if_needed(page, url)
        login.fill.assert_called_once_with("test-login")
        password.fill.assert_called_once_with("test-password")
        page.get_by_role.return_value.click.assert_called_once()
        page.goto.assert_called_once_with(url, wait_until="domcontentloaded")

    def test_missing_credentials_require_manual_login(self):
        page = Mock(url="https://www.facebook.com/login/")
        with (
            patch.dict("os.environ", MESSENGER_LOGIN="", MESSENGER_PASSWORD=""),
            self.assertRaises(MessengerNotificationError),
        ):
            log_in_if_needed(page, "https://www.facebook.com/messages/e2ee/t/123")
        page.locator.return_value.fill.assert_not_called()

    def test_untrusted_login_form_stops_before_entering_credentials(self):
        page = Mock(url="https://example.com/login/")
        with self.assertRaises(MessengerNotificationError):
            log_in_if_needed(page, "https://www.facebook.com/messages/e2ee/t/123")
        page.locator.return_value.fill.assert_not_called()

    def test_failed_messenger_does_not_repeat_telegram_notification(self):
        result = {"Klub": {"2026-12-16": [("Kort 1", [{
            "start_time": "18:00:00", "duration": 90, "price": "270 PLN"
        }])]}}
        telegram = Mock()
        messenger = Mock(side_effect=[MessengerNotificationError("offline"), None])
        with (
            patch("builtins.open", mock_open(read_data="{}")),
            patch("builtins.print"),
            patch("scaner.notification_senders", return_value={
                "telegram": telegram, "messenger": messenger
            }),
            patch("scaner.search_and_filter", return_value=result),
            patch("scaner.time.sleep", side_effect=[None, None, StopIteration]),
        ):
            with self.assertRaises(StopIteration):
                scaner.main()
        telegram.assert_called_once()
        self.assertEqual(messenger.call_count, 2)
        self.assertEqual(messenger.call_args_list[0], messenger.call_args_list[1])

    def test_print_does_not_require_messenger_settings(self):
        with (
            patch("builtins.open", mock_open(read_data="{}")),
            patch.dict("os.environ", NOTIFICATION_CHANNELS="messenger", MESSENGER_CHAT_URL=""),
            patch("scaner.search_and_filter", return_value={}),
            patch("scaner.notification_senders") as senders,
        ):
            scaner.main(print_slots=True)
        senders.assert_not_called()


if __name__ == "__main__":
    unittest.main()
