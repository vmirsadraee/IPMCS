"""Optional browser smoke test using synthetic HTTP responses only.

Start "npm run preview -- --host 127.0.0.1 --port 4177" in frontend first.
Requires Python Playwright and Chromium. No real credentials or provider traffic.
"""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:4177"
TOKEN = "a" * 43
ACCOUNT = {"username": "test-member", "display_name": "Test member", "role": "member"}


def run():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH") or None, headless=True)
        context = browser.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        state = {"options": {"email_registration": True, "google_signin": True},
                 "account": None, "login_status": 200, "complete_status": 201,
                 "google_url": "https://accounts.google.com/o/oauth2/v2/auth?state=synthetic"}
        requests = []
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def handle(route):
            req = route.request
            path = urlparse(req.url).path
            requests.append((path, req.method, req.post_data_json if req.post_data else None))
            status, body = 200, {}
            if path.endswith("/auth/me"):
                status, body = (200, state["account"]) if state["account"] else (401, {})
            elif path.endswith("/auth/options"):
                status, body = (200, state["options"]) if state["options"] is not None else (503, {})
            elif path.endswith("/auth/login"):
                status = state["login_status"]
                if status == 200:
                    state["account"] = ACCOUNT
                    body = ACCOUNT
            elif path.endswith("/auth/logout"):
                state["account"] = None
                body = {"status": "ok"}
            elif path.endswith("/registration/start"):
                status, body = 202, {"status": "email_requested"}
            elif path.endswith("/registration/complete"):
                status, body = state["complete_status"], {"status": "registered"}
            elif path.endswith("/google/start"):
                body = {"authorization_url": state["google_url"]}
            elif path.endswith("/projects"):
                body = []
            elif path.endswith("/dashboard/summary"):
                body = {}
            route.fulfill(status=status, json=body)

        page.route("**/api/**", handle)
        # Intercept the provider too; never send even synthetic data externally.
        page.route("https://accounts.google.com/**", lambda route: route.fulfill(
            status=200, content_type="text/html", body="<h1>Mock provider</h1>"))

        def open_page(path="/"):
            # A provider callback and emailed link are document navigations,
            # not in-app hash changes.
            page.goto("about:blank")
            page.goto(BASE + path)
            expect(page.locator(".auth-card")).to_be_visible()

        def click(name):
            page.get_by_role("button", name=name, exact=True).click()

        def check_no_overflow():
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        open_page()
        expect(page.get_by_role("button", name="Continue with Google")).to_be_visible()
        expect(page.get_by_text("New accounts include 7 days", exact=False)).to_be_visible()
        check_no_overflow()
        if os.environ.get("IPMCS_SCREENSHOT_DIR"):
            target = Path(os.environ["IPMCS_SCREENSHOT_DIR"])
            target.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=target / "login-desktop.png")

        # Email start sends only the address, and uses generic anti-enumeration copy.
        click("Create an account")
        page.locator('[name=email]').fill("test@example.test")
        click("Send verification link")
        expect(page.get_by_role("heading", name="Check your email")).to_be_visible()
        assert ("/api/auth/registration/start", "POST", {"email": "test@example.test"}) in requests
        click("Back to sign in")
        expect(page.get_by_role("heading", name="Sign in")).to_be_visible()
        print("PASS email initiation and return")

        # Real fragment parsing and form submission; mismatches do not reach API.
        open_page("/register#token=" + TOKEN)
        expect(page.get_by_role("heading", name="Complete registration")).to_be_visible()
        expect(page.locator('[name=display_name]')).to_be_visible()
        assert page.url == BASE + "/"
        assert not page.evaluate("JSON.stringify(localStorage)").count(TOKEN)
        assert not page.evaluate("JSON.stringify(sessionStorage)").count(TOKEN)
        page.locator('[name=display_name]').fill("Test member")
        page.locator('[name=password]').fill(" exact password ")
        page.locator('[name=confirmation]').fill("wrong password")
        click("Complete registration")
        expect(page.get_by_role("alert")).to_contain_text("Passwords do not match")
        assert not any(x[0].endswith("/registration/complete") for x in requests)
        page.locator('[name=confirmation]').fill(" exact password ")
        click("Complete registration")
        expect(page.get_by_role("status", name="")).to_contain_text("Your account is ready")
        assert ("/api/auth/registration/complete", "POST",
                {"token": TOKEN, "display_name": "Test member", "password": " exact password "}) in requests
        expect(page.locator('[name=password]')).to_have_value("")
        print("PASS verification, exact password, fragment and storage handling")

        state["complete_status"] = 400
        open_page("/register#token=" + TOKEN)
        page.locator('[name=display_name]').fill("Test")
        page.locator('[name=password]').fill("a synthetic password")
        page.locator('[name=confirmation]').fill("a synthetic password")
        click("Complete registration")
        expect(page.get_by_text("This registration link is invalid", exact=False)).to_be_visible()
        expect(page.locator('[name=email]')).to_be_visible()
        print("PASS expired proof")

        # Mobile and RTL with the same production styles.
        page.set_viewport_size({"width": 360, "height": 780})
        open_page()
        expect(page.get_by_role("button", name="Continue with Google")).to_be_visible()
        click("فارسی")
        expect(page.locator(".auth-page")).to_have_attribute("dir", "rtl")
        expect(page.get_by_role("heading", name="ورود به سیستم")).to_be_visible()
        check_no_overflow()
        if os.environ.get("IPMCS_SCREENSHOT_DIR"):
            page.screenshot(path=target / "login-mobile-fa.png")
        click("English")
        print("PASS mobile Persian and English")

        # No synthetic callback can replace the server session check.
        open_page("/#google=success")
        expect(page.get_by_text("No active session", exact=False)).to_be_visible()
        assert page.url == BASE + "/"
        open_page("/#google=existing-account")
        expect(page.get_by_text("This email already belongs", exact=False)).to_be_visible()
        print("PASS Google result and no-session check")

        state["google_url"] = "https://untrusted.example.test/no"
        open_page()
        click("Continue with Google")
        expect(page.get_by_role("alert")).to_contain_text("Google sign-in could not be completed")
        assert page.url == BASE + "/"
        state["google_url"] = "https://accounts.google.com/o/oauth2/v2/auth?state=synthetic"
        click("Continue with Google")
        expect(page.get_by_role("heading", name="Mock provider")).to_be_visible()
        print("PASS Google redirect allowlist")

        # Disabled flags keep existing accounts usable.
        state["options"] = {"email_registration": False, "google_signin": False}
        open_page()
        expect(page.get_by_text("First use:", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="Continue with Google")).to_have_count(0)
        expect(page.get_by_role("button", name="Create an account")).to_have_count(0)
        state["login_status"] = 403
        page.locator('[name=username]').fill("test-member")
        page.locator('[name=password]').fill("synthetic password")
        click("Sign in")
        expect(page.get_by_role("alert")).to_contain_text("Access has expired")
        state["login_status"] = 200
        page.locator('[name=password]').fill("synthetic password")
        click("Sign in")
        expect(page.locator(".auth-page")).to_have_count(0)
        print("PASS legacy login and expired access")

        # A registration link must not replace an already authenticated account.
        page.goto(BASE + "/register#token=" + TOKEN)
        expect(page.locator(".app-layout")).to_be_visible()
        assert page.url == BASE + "/"
        print("PASS active account preserved")

        state["account"] = None
        state["options"] = None
        open_page()
        expect(page.get_by_text("Other sign-in options could not be checked", exact=False)).to_be_visible()
        state["options"] = {"email_registration": True, "google_signin": True}
        click("Try again")
        expect(page.get_by_role("button", name="Continue with Google")).to_be_visible()
        print("PASS discovery failure and recovery")
        assert not errors, errors
        context.close()
        browser.close()


if __name__ == "__main__":
    run()
