"""Exercise the Phase 8 UI against a temporary database and a real FastAPI process."""
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright
from sqlalchemy.orm import Session

from app.auth import create_user
from app.database import open_database
from app.schemas import UserCreate


def main():
    with tempfile.TemporaryDirectory() as folder, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        database = Path(folder) / "browser.sqlite"
        password = secrets.token_urlsafe(24)
        env = dict(os.environ, DATABASE_BACKEND="sqlite", DATABASE_PATH=str(database), ENGINEER_USERNAME="engineer",
                   ENGINEER_PASSWORD=password, JWT_SECRET=secrets.token_urlsafe(48), GEMINI_API_KEY="")
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port)],
                                  env=env, stdout=subprocess.DEVNULL)
        try:
            with httpx.Client(trust_env=False) as api:
                for _ in range(250):
                    try:
                        if api.get(url+"/api/health").is_success:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.2)
                else:
                    raise RuntimeError("Server did not start")
            engine = open_database(database)
            with Session(engine) as db:
                create_user(db, UserCreate(username="manager",password=password,role="admin"))
            engine.dispose()
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=os.getenv("BROWSER_EXECUTABLE"))
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url)
                def login(name):
                    page.locator("#username").fill(name)
                    page.locator("#password").fill(password)
                    page.get_by_role("button",name="Sign in",exact=True).click()
                    expect(page.locator(".user")).to_contain_text(name)
                def button(label):
                    return page.get_by_role("button",name=label,exact=True)
                login("manager")
                button("Knowledge").click()
                doc = page.locator("#publishReference")
                doc.locator("[name=code]").fill("LAB1")
                doc.locator("[name=title]").fill("Compressor reference")
                doc.locator("[name=file]").set_input_files({
                    "name":"reference.txt","mimeType":"text/plain",
                    "buffer":b"Compressor temperature validation inspection and pressure drift"})
                button("Publish document").click()
                expect(page.get_by_role("cell",name="LAB1")).to_be_visible()
                page.locator("#knowledgeSearch input").fill("Compressor temperature validation inspection and pressure drift")
                button("Search evidence").click()
                expect(page.get_by_text("Untrusted upload",exact=True)).to_be_visible()
                page.once("dialog",lambda dialog:dialog.accept())
                button("Archive").click()
                expect(page.get_by_text("archived",exact=True)).to_be_visible()
                button("Users").click()
                form = page.locator("form[data-management=create]")
                form.locator("[name=username]").fill("viewer")
                form.locator("[name=password]").fill(password)
                button("Create user").click()
                expect(page.get_by_role("heading",name="viewer")).to_be_visible()
                page.locator("#add").click()
                page.locator("#code").fill("M1")
                page.locator("#mname").fill("Demonstrator")
                button("Register machine").click()
                button("Machines").click()
                page.get_by_text("Edit machine",exact=True).click()
                editor = page.locator("[data-management=machine]")
                editor.locator("[name=location]").fill("Lab 8")
                editor.locator("[name=active]").select_option("false")
                button("Save machine").click()
                expect(page.get_by_role("cell",name="Lab 8")).to_be_visible()
                expect(page.get_by_role("cell",name="Inactive")).to_be_visible()
                filters = page.locator("[data-management=filter]")
                filters.locator("[name=q]").fill("no match")
                button("Apply filters").click()
                expect(page.get_by_text("No records available.")).to_be_visible()
                button("Sign out").click()
                login("viewer")
                expect(button("Users")).to_have_count(0)
                expect(button("Knowledge")).to_have_count(0)
                expect(button("AI assistant")).to_have_count(0)
                expect(page.locator("#add")).to_be_hidden()
                button("Machines").click()
                expect(page.get_by_role("cell",name="Lab 8")).to_be_visible()
                expect(page.get_by_text("Edit machine",exact=True)).to_have_count(0)
                assert not errors, errors
                browser.close()
        finally:
            server.terminate()
            server.wait(timeout=30)
    print("Phase 8 administrator and operator browser checks passed.")


if __name__ == "__main__":
    main()
