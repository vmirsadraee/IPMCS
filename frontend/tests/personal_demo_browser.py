"""Optional built-frontend smoke test; synthetic API, no real project data.

Run npm run build, then npm run preview -- --host 127.0.0.1 --port 4177.
Requires Python Playwright and Chromium (CHROMIUM_PATH optional).
"""
import os
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright, expect

BASE = "http://127.0.0.1:4177"
ACCOUNT = {"username": "synthetic", "role": "member", "display_name": "Example user"}
EXAMPLE = {"id": 123, "name": "Synthetic reservoir", "code": "DEMO-RESERVOIR-TEST",
           "instance_id": "a"*32}


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH") or None, headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        state = {"available": True, "project": None}
        calls = []
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def handle(route):
            req = route.request
            path = urlparse(req.url).path
            calls.append((req.method, path))
            project = state["project"]
            status, body = 200, {}
            if path == "/api/auth/me":
                body = ACCOUNT
            elif path == "/api/demo-project" and req.method == "GET":
                body = state
            elif path == "/api/demo-project" and req.method == "POST":
                assert req.headers.get("x-ipmcs-account") == ACCOUNT["username"]
                state["project"] = EXAMPLE
                status, body = 201, EXAMPLE
            elif path == "/api/demo-project/" + EXAMPLE["instance_id"] and req.method == "DELETE":
                assert req.headers.get("x-ipmcs-account") == ACCOUNT["username"]
                state["project"] = None
                body = {"status": "deleted", "id": EXAMPLE["id"]}
            elif path == "/api/projects":
                body = [{**project, "status": "active", "access_level": "owner", "description": ""}] if project else []
            elif path == "/api/dashboard/summary":
                body = {"total_projects": int(project is not None), "active_projects": int(project is not None),
                        "planning_projects": 0, "completed_projects": 0, "on_hold_projects": 0}
            elif path.endswith("/management-report"):
                status = 404  # not relevant to this control; backend tests exercise real reports
            route.fulfill(status=status, json=body)

        page.route("**/api/**", handle)
        page.goto(BASE)
        expect(page.get_by_role("button", name="Add example project")).to_be_visible()
        if os.getenv("IPMCS_SCREENSHOT_DIR"):
            target = Path(os.environ["IPMCS_SCREENSHOT_DIR"])
            target.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=target / "demo-dashboard.png")
        page.get_by_role("button", name="Add example project").click()
        expect(page.get_by_text("Example project added to your account.")).to_be_visible()
        expect(page.get_by_role("link", name="Open example")).to_have_attribute("href", "/projects/123")
        assert calls.count(("POST", "/api/demo-project")) == 1

        # Cancel is non-destructive.
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("button", name="Remove example project").click()
        assert not any(method == "DELETE" for method, _ in calls)
        expect(page.get_by_role("link", name="Open example")).to_be_visible()

        # Confirm sends the exact server-issued instance, not an arbitrary project ID.
        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Remove example project").click()
        expect(page.get_by_text("Example project removed.")).to_be_visible()
        assert ("DELETE", "/api/demo-project/" + EXAMPLE["instance_id"]) in calls
        expect(page.get_by_role("button", name="Add example project")).to_be_visible()
        print("PASS add, open link, cancel, delete and refresh")

        # RTL/mobile: use existing language preference and reload app.
        page.evaluate('localStorage.setItem("ipmcs-language", "fa")')
        page.set_viewport_size({"width": 360, "height": 780})
        page.reload()
        expect(page.get_by_role("button", name="افزودن پروژه نمونه")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if os.getenv("IPMCS_SCREENSHOT_DIR"):
            page.screenshot(path=target / "demo-dashboard-mobile.png")
        print("PASS Persian mobile layout")

        state["available"] = False
        page.reload()
        expect(page.locator(".workspace-portfolio-cards")).to_be_visible()
        expect(page.get_by_role("button", name="افزودن پروژه نمونه")).to_have_count(0)
        print("PASS unavailable template hidden")
        assert not errors, errors
        browser.close()


if __name__ == "__main__":
    main()
