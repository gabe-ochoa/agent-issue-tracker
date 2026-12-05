"""Drive Chromium through the real sign-in and issue forms in two viewports."""
import os
import sys
import tempfile
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from support import Instance


def workflow(browser, width, height, tmp):
    instance = Instance(tmp / f"store-{width}")
    instance.start()
    context = browser.new_context(
        viewport={"width": width, "height": height},
        is_mobile=width < 600,
        has_touch=width < 600,
    )
    page = context.new_page()
    errors = []
    outbound = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "request",
        lambda req: outbound.append(req.url)
        if not req.url.startswith(instance.origin + "/")
        else None,
    )
    page.set_default_timeout(5000)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def nav(name):
        if width < 600:
            button("Toggle navigation").click()
        page.get_by_role("navigation").get_by_role("link", name=name).click()

    def fit():
        assert page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth"
        ), "Page exceeds viewport"
        if page.locator("dialog[open]").count():
            assert page.locator("dialog").evaluate(
                "(e)=>e.scrollWidth<=e.clientWidth+1"
            ), "Dialog exceeds viewport"

    def snap(suffix):
        fit()
        if os.getenv("TRACKER_EVIDENCE"):
            page.screenshot(
                path=str(Path(os.environ["TRACKER_EVIDENCE"]) / f"{width}-{suffix}.png")
            )

    try:
        page.goto(instance.origin)
        expect(
            page.get_by_role("heading", name="Sign in to your workspace")
        ).to_be_visible()
        page.get_by_label("Sign-in code").fill(instance.cli("login-code"))
        button("Sign in").click()
        expect(page.get_by_role("heading", name="No issues yet")).to_be_visible()
        snap("empty")
        page.keyboard.press("Alt+c")
        expect(page.get_by_role("dialog")).to_have_count(0)
        page.keyboard.press("Shift+C" if width > 600 else "c")
        expect(page.get_by_role("dialog")).to_be_visible()
        page.get_by_label("Title", exact=True).fill("Browser verification issue")
        page.get_by_label("Description").fill(
            "Temporary fixture for the local acceptance test."
        )
        page.get_by_label("Priority").select_option("High")
        page.get_by_label("Assignee").fill("Test owner")
        page.get_by_label("Labels (comma-separated)").fill("review, mobile")
        page.locator("summary").click()
        page.get_by_label("Decision needed").fill("Which viewport should we verify?")
        page.get_by_label("Decision owner").fill("Test reviewer")
        page.get_by_label("GitHub PR URLs (one per line)").fill(
            "https://github.com/example/fixture/pull/7"
        )
        fit()
        page.locator("#editor").get_by_role(
            "button", name="Create issue", exact=True
        ).click()
        expect(
            page.get_by_role("heading", name="Browser verification issue")
        ).to_be_visible()
        expect(
            page.get_by_role("link", name="example/fixture/pull/7")
        ).to_have_attribute("rel", "noopener noreferrer")
        for kind in ["Comment", "Handoff"]:
            page.get_by_label("New note").fill("Local test " + kind)
            page.get_by_label("Note type").select_option(kind)
            button("Add note").click()
            expect(
                page.locator("article").filter(has_text="Local test " + kind)
            ).to_be_visible()
        button("Edit issue").click()
        page.get_by_label("Title", exact=True).fill("Updated verification issue")
        page.get_by_label("Status", exact=True).select_option("In progress")
        button("Save changes").click()
        expect(
            page.get_by_role("heading", name="Updated verification issue")
        ).to_be_visible()
        # Two actual tabs start from the same revision. Only the newer edit survives.
        parallel = context.new_page()
        parallel.goto(page.url)
        parallel.get_by_role("button", name="Edit issue").click()
        button("Edit issue").click()
        page.get_by_label("Priority", exact=True).select_option("Medium")
        button("Save changes").click()
        expect(page.locator("dd").filter(has_text="Medium")).to_be_visible()
        parallel.get_by_label("Priority", exact=True).select_option("Low")
        parallel.get_by_role("button", name="Save changes").click()
        expect(parallel.get_by_role("alert")).to_contain_text("This issue changed")
        parallel.close()
        snap("detail")
        button("Close").click()
        nav("Needs You")
        expect(page.locator(".issue-row")).to_contain_text("Test reviewer")
        button("Board").click()
        expect(
            page.locator(".group").filter(
                has=page.get_by_role("heading", name="In progress", exact=True)
            )
        ).to_contain_text("ENG-1")
        if width > 600:
            todo = page.locator(".kanban .group").filter(
                has=page.get_by_role("heading", name="Todo", exact=True)
            )
            page.locator(".ticket").drag_to(todo)
            expect(todo.locator(".ticket")).to_contain_text("ENG-1")
        snap("board")
        page.locator(".ticket").click()
        button("Resolve decision").click()
        expect(button("Resolve decision")).to_have_count(0)
        button("Close").click()
        expect(page.get_by_role("heading", name="No open decisions")).to_be_visible()
        nav("Operations")
        button("New issue").click()
        expect(page.get_by_label("Project", exact=True)).to_have_value("OPS")
        page.get_by_label("Title", exact=True).fill("Operations test issue")
        page.locator("#editor").get_by_role(
            "button", name="Create issue", exact=True
        ).click()
        expect(page.locator(".detail-key")).to_contain_text("OPS-1")
        button("Close").click()
        nav("All issues")
        button("List").click()
        page.keyboard.press("/")
        expect(page.get_by_label("Search issues")).to_be_focused()
        page.get_by_label("Search issues").fill("ENG-1")
        expect(page.locator(".issue-row")).to_have_count(1)
        page.get_by_label("Search issues").fill("")
        expect(page.locator(".issue-row")).to_have_count(2)
        page.locator("#filter").click()
        page.get_by_label("Filter by label").select_option("mobile")
        expect(page.locator(".issue-row")).to_have_count(1)
        page.get_by_label("Filter by label").select_option("")
        page.locator("#filter").click()
        snap("list")
        page.locator(".issue-row").filter(has_text="ENG-1").click()
        instance.stop()
        instance.start()
        page.reload()
        expect(
            page.get_by_role("heading", name="Updated verification issue")
        ).to_be_visible()
        expect(page.locator("article")).to_have_count(3)
        button("Close").click()
        if width < 600:
            button("Toggle navigation").click()
        button("Sign out").click()
        expect(button("Sign in")).to_be_visible()
        assert not errors, errors
        assert not outbound, outbound
        print(
            f"PASS {width}x{height}: sign-in, create in both queues, detail/edit, notes, PR, owned decision, board/list, search/label, restart, sign-out, viewport fit, zero page errors/outbound requests.",
            flush=True,
        )
    finally:
        context.close()
        instance.stop()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            for width, height in ((1440, 900), (390, 844)):
                workflow(browser, width, height, Path(tmp))
        finally:
            browser.close()
