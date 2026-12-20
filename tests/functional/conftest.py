"""Selenium WebDriver fixtures + screenshot capture for failed tests."""
import os
import time
from datetime import datetime

import pytest
import requests
from selenium import webdriver

BASE_URL = os.getenv("BASE_URL", "http://localhost:8081").rstrip("/")
SELENIUM_URL = os.getenv("SELENIUM_URL", "http://localhost:4444/wd/hub")
REPORT_DIR = os.getenv("REPORT_DIR", "reports")
SCREENSHOT_DIR = os.path.join(REPORT_DIR, "screenshots")


def wait_for(url, timeout=180):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if requests.get(url, timeout=3).status_code == 200:
                return
        except requests.RequestException:
            pass
        time.sleep(3)
    raise RuntimeError(f"{url} not ready after {timeout}s")


@pytest.fixture(scope="session")
def base_url():
    wait_for(f"{BASE_URL}/api/status")  # frontend AND all backend services must be UP
    return BASE_URL


@pytest.fixture(scope="session")
def driver():
    wait_for(SELENIUM_URL.replace("/wd/hub", "") + "/status")
    options = webdriver.ChromeOptions()
    options.add_argument("--headless=new")
    options.add_argument("--window-size=1366,900")
    options.add_argument("--no-sandbox")
    drv = webdriver.Remote(command_executor=SELENIUM_URL, options=options)
    drv.implicitly_wait(5)
    yield drv
    drv.quit()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    """On failure, save a browser screenshot and embed it into the pytest-html report."""
    outcome = yield
    report = outcome.get_result()
    if report.when != "call" or not report.failed:
        return
    drv = item.funcargs.get("driver")
    if drv is None:
        return
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    name = f"{item.name}_{datetime.now():%Y%m%d_%H%M%S}.png"
    path = os.path.join(SCREENSHOT_DIR, name)
    drv.save_screenshot(path)
    try:
        from pytest_html import extras
        report.extras = getattr(report, "extras", []) + [
            extras.image(drv.get_screenshot_as_base64(), mime_type="image/png"),
            extras.url(drv.current_url),
        ]
    except ImportError:
        pass
    print(f"Screenshot of failure saved to {path}")
