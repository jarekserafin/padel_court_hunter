import json
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from messenger_notification import send_messenger_notification


class MessengerBrowserTests(unittest.TestCase):
    def test_waits_for_new_message_acknowledgement_without_reloading(self):
        text = "Znaleziono nowe terminy:\n\nLoba Padel:\n2026-12-16 (środa):\n Kort: Padel 8\n 18:00:00, 90min"
        url = "https://www.facebook.com/messages/e2ee/t/123"
        html = r"""
            <meta charset="utf-8">
            <div id="sidebar"></div>
            <div role="log">Ładowanie…</div>
            <div role="textbox" contenteditable="true"></div>
            <script>
                const text = TEXT_VALUE;
                const history = document.querySelector('[role="log"]');
                const editor = document.querySelector('[role="textbox"]');
                window.acknowledged = [];
                document.querySelector('#sidebar').textContent = text;

                function message(value) {
                    const article = document.createElement('article');
                    const content = document.createElement('div');
                    for (const line of value.split('\n')) {
                        const paragraph = document.createElement('div');
                        paragraph.textContent = line;
                        content.append(paragraph);
                    }
                    article.append(content);
                    history.append(article);
                    return article;
                }

                function acknowledge(article, asText = false) {
                    const status = document.createElement('span');
                    if (asText) {
                        status.textContent = 'Wysłano teraz';
                    } else {
                        status.setAttribute('role', 'img');
                        status.setAttribute('aria-label', 'Dostarczono');
                        status.textContent = '✓';
                    }
                    article.append(status);
                }

                setTimeout(() => {
                    history.textContent = '';
                    acknowledge(message(text));
                }, 150);

                editor.addEventListener('keydown', event => {
                    if (event.key !== 'Enter') return;
                    event.preventDefault();
                    const value = editor.innerText;
                    editor.textContent = '';
                    const article = message(value);
                    setTimeout(() => {
                        window.acknowledged.push(value);
                        acknowledge(article, true);
                    }, 300);
                });
            </script>
        """.replace("TEXT_VALUE", json.dumps(text))

        with sync_playwright() as playwright:
            if not Path(playwright.chromium.executable_path).exists():
                self.skipTest("Install Chromium with python -m playwright install chromium")
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page()
                page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html"))
                navigations = []
                page.on("framenavigated", lambda frame: navigations.append(frame.url))
                with (
                    patch("messenger_notification.messenger_page") as session,
                    patch("messenger_notification.chat_url", return_value=url),
                ):
                    session.return_value.__enter__.return_value = page
                    send_messenger_notification(text)
                acknowledged = page.evaluate("window.acknowledged")
                self.assertEqual(len(acknowledged), 1)
                self.assertEqual(" ".join(acknowledged[0].split()), " ".join(text.split()))
                self.assertEqual(navigations, [url])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
