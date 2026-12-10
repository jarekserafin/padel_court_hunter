import os
import re
from argparse import ArgumentParser
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent
load_dotenv(PROJECT_DIR / ".env")
COMPOSER_SELECTOR = '[role="textbox"][contenteditable="true"]:visible'
LOGIN_SELECTOR = 'input[name="email"]:visible'
PIN_LABEL = re.compile(r"^(Kod PIN|PIN|PIN code|Enter PIN)$", re.I)
HISTORY_LOADING = re.compile(r"^\s*(Ładowanie|Loading)[.…]*\s*$", re.I)
DELIVERY_STATUS = re.compile(
    r"^(Wysłano|Dostarczon[aoe]|Wyświetlon[aeo]|Sent|Delivered|Seen|Read)\b", re.I
)
DELIVERY_STATUS_TEXT = re.compile(
    r"^(Wysłano|Dostarczon[aoe]|Wyświetlon[aeo]|Sent|Delivered|Seen|Read)\s+\S", re.I
)


class MessengerNotificationError(RuntimeError):
    pass


class MessengerDeliveryUncertain(MessengerNotificationError):
    pass


def browser_error_details(error: Exception) -> str:
    details = str(error).split("\nAria snapshot:", 1)[0]
    for key in ("MESSENGER_LOGIN", "MESSENGER_PASSWORD", "MESSENGER_PIN"):
        value = os.getenv(key)
        if value:
            details = details.replace(value, "[ukryte]")
    return details[:2000]


def validate_chat_url(url: str) -> str:
    parsed = urlparse(url)
    valid_path = (
        r"/messages/(?:e2ee/)?t/[0-9]+/?"
        if parsed.hostname in {"facebook.com", "www.facebook.com"}
        else r"/(?:e2ee/)?t/[0-9]+/?"
    )
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {
            "facebook.com", "www.facebook.com", "messenger.com", "www.messenger.com"
        }
        or parsed.username
        or parsed.password
        or parsed.port not in {None, 443}
        or not re.fullmatch(valid_path, parsed.path)
    ):
        raise ValueError("MESSENGER_CHAT_URL musi wskazywać konkretną rozmowę HTTPS.")
    return parsed._replace(query="", fragment="", path=parsed.path.rstrip("/")).geturl()


def chat_url() -> str:
    return validate_chat_url(os.getenv("MESSENGER_CHAT_URL", "").strip())


@contextmanager
def messenger_page(headless: bool):
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as error:
        raise MessengerNotificationError(
            "Zainstaluj zależności oraz Chromium zgodnie z README."
        ) from error

    profile = Path(os.getenv("MESSENGER_PROFILE_DIR", ".messenger-profile"))
    if not profile.is_absolute():
        profile = PROJECT_DIR / profile
    profile.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                user_data_dir=profile, headless=headless
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.set_default_timeout(30_000)
                yield page
            finally:
                context.close()
    except (Error, AssertionError) as error:
        raise MessengerNotificationError(
            f"Błąd przeglądarki Messengera. {browser_error_details(error)}"
        ) from None


def log_in_if_needed(page, url: str) -> None:
    from playwright.sync_api import TimeoutError

    page.locator(f'{COMPOSER_SELECTOR}, {LOGIN_SELECTOR}').or_(
        page.get_by_label(PIN_LABEL)
    ).first.wait_for(state="visible")
    login = page.locator(LOGIN_SELECTOR)
    if not login.is_visible():
        return

    destination = urlparse(page.url)
    if destination.scheme != "https" or destination.hostname not in {
        "facebook.com", "www.facebook.com", "messenger.com", "www.messenger.com"
    }:
        raise MessengerNotificationError("Formularz logowania ma nieoczekiwany adres.")

    username = os.getenv("MESSENGER_LOGIN", "").strip()
    password = os.getenv("MESSENGER_PASSWORD", "")
    if not username or not password:
        raise MessengerNotificationError(
            "Ustaw MESSENGER_LOGIN i MESSENGER_PASSWORD w .env "
            "lub uruchom ręczne logowanie przez --login."
        )

    cookies = page.get_by_role("button", name=re.compile(
        r"Decline optional cookies|Only allow essential cookies|"
        r"Odrzuć opcjonalne pliki cookie|Zezwól tylko na niezbędne", re.I
    ))
    if cookies.is_visible():
        cookies.click()
    try:
        login.fill(username)
        page.locator('input[name="pass"]').fill(password)
        page.get_by_role("button", name=re.compile(r"^(Log in|Zaloguj się)$", re.I)).click()
        login.wait_for(state="hidden")
    except TimeoutError:
        raise MessengerNotificationError(
            "Logowanie nie powiodło się. Sprawdź dane w .env "
            "lub dokończ weryfikację przez --login."
        ) from None
    page.wait_for_load_state("domcontentloaded")
    if re.search(r"/(checkpoint|two_step_verification|challenge)(/|$)", urlparse(page.url).path):
        raise MessengerNotificationError(
            "Facebook wymaga dodatkowej weryfikacji konta. Dokończ ją przez --login."
        )
    if page.url.rstrip("/") != url:
        page.goto(url, wait_until="domcontentloaded")


def unlock_history_if_needed(page) -> None:
    from playwright.sync_api import TimeoutError

    pin_field = page.get_by_label(PIN_LABEL)
    page.locator(COMPOSER_SELECTOR).or_(pin_field).first.wait_for(state="visible")
    if not pin_field.is_visible():
        return

    destination = urlparse(page.url)
    if destination.scheme != "https" or destination.hostname not in {
        "facebook.com", "www.facebook.com", "messenger.com", "www.messenger.com"
    }:
        raise MessengerNotificationError("Formularz PIN-u ma nieoczekiwany adres.")
    pin = os.getenv("MESSENGER_PIN", "").strip()
    if not pin:
        raise MessengerNotificationError(
            "Ustaw MESSENGER_PIN w .env lub odblokuj historię ręcznie przez --login."
        )
    try:
        pin_field.fill(pin)
        pin_field.wait_for(state="hidden")
    except TimeoutError:
        raise MessengerNotificationError(
            "Messenger nie odblokował historii. Sprawdź MESSENGER_PIN "
            "lub dokończ odblokowanie przez --login."
        ) from None


def open_chat(page, url: str, automatic_login: bool = True):
    from playwright.sync_api import TimeoutError

    page.goto(url, wait_until="domcontentloaded")
    if automatic_login:
        log_in_if_needed(page, url)
        unlock_history_if_needed(page)
    composer = page.locator(COMPOSER_SELECTOR)
    try:
        composer.wait_for(state="visible")
        composer.click(trial=True)
    except TimeoutError as error:
        raise MessengerNotificationError(
            "Pole wiadomości jest niedostępne. Uruchom --login i sprawdź "
            "weryfikację konta, PIN historii rozmów oraz dostęp do grupy."
        ) from error
    try:
        actual_url = validate_chat_url(page.url)
    except ValueError as error:
        raise MessengerNotificationError("Messenger wymaga ponownego logowania.") from error
    if actual_url != url:
        raise MessengerNotificationError("Messenger przekierował na inną rozmowę.")
    return composer


def send_messenger_notification(notification_text: str) -> None:
    url = chat_url()
    headless = os.getenv("MESSENGER_HEADLESS", "true").lower() != "false"
    with messenger_page(headless=headless) as page:
        from playwright.sync_api import Error, expect

        message_pattern = re.compile(
            r"\s*".join(re.escape(part) for part in notification_text.split())
        )
        stage = "otwieranie rozmowy"
        submitted = False
        try:
            composer = open_chat(page, url)
            stage = "ładowanie historii rozmowy"
            history = page.get_by_role("log")
            expect(history).not_to_have_text(HISTORY_LOADING, timeout=60_000)
            messages = history.get_by_role("article").filter(
                has=page.get_by_text(message_pattern)
            )
            previous_count = messages.count()
            stage = "wpisywanie wiadomości"
            composer.fill(notification_text)
            stage = "wysyłanie wiadomości"
            submitted = True
            composer.press("Enter")
            stage = "potwierdzanie wysłania"
            expect(composer).to_have_text("")
            expect(messages).to_have_count(previous_count + 1, timeout=30_000)
            sent_message = messages.last
            delivery_status = sent_message.get_by_role("img", name=DELIVERY_STATUS).or_(
                sent_message.get_by_text(DELIVERY_STATUS_TEXT)
            ).first
            expect(delivery_status).to_be_visible(timeout=60_000)
        except (Error, AssertionError) as error:
            delivery = " Wiadomość mogła zostać wysłana." if submitted else ""
            error_type = MessengerDeliveryUncertain if submitted else MessengerNotificationError
            raise error_type(
                f"Messenger, etap „{stage}”.{delivery} {browser_error_details(error)}"
            ) from None


def main():
    parser = ArgumentParser(description="Sesja dedykowanego konta Messengera")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--login", action="store_true", help="Otwórz logowanie i weryfikację")
    actions.add_argument("--check", action="store_true", help="Sprawdź dostęp do rozmowy")
    args = parser.parse_args()
    url = chat_url()
    with messenger_page(headless=False) as page:
        if args.login:
            from playwright.sync_api import TimeoutError

            page.goto(url, wait_until="domcontentloaded")
            try:
                log_in_if_needed(page, url)
                unlock_history_if_needed(page)
            except MessengerNotificationError as error:
                print(str(error))
            except TimeoutError:
                print("Facebook wymaga ręcznego dokończenia logowania lub odblokowania rozmów.")
            else:
                open_chat(page, url, automatic_login=False)
                print("Sesja zapisana, rozmowa dostępna, pole wiadomości gotowe.")
                return
            input("Dokończ weryfikację w przeglądarce i naciśnij Enter tutaj. ")
        open_chat(page, url, automatic_login=not args.login)
        print("Sesja zapisana, rozmowa dostępna, pole wiadomości gotowe.")


if __name__ == "__main__":
    try:
        main()
    except MessengerNotificationError as error:
        raise SystemExit(str(error)) from None
