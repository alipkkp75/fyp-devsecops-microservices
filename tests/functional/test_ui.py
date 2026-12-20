"""Selenium WebDriver functional tests for the ShopLite microservices application.

They exercise real user workflows through the browser, which in turn drive the
frontend -> user/product/order services -> PostgreSQL interactions.
"""
import uuid

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select, WebDriverWait


def wait(driver, timeout=15):
    return WebDriverWait(driver, timeout)


def test_home_page_loads(driver, base_url):
    driver.get(base_url + "/")
    assert "ShopLite" in driver.title
    assert driver.find_element(By.ID, "page-title").text == "Product Catalogue"


def test_product_catalogue_from_product_service(driver, base_url):
    driver.get(base_url + "/")
    names = [e.text for e in driver.find_elements(By.CSS_SELECTOR, "#products-table .product-name")]
    assert len(names) >= 6
    assert "Laptop" in names


def test_navigation_links(driver, base_url):
    driver.get(base_url + "/")
    driver.find_element(By.ID, "nav-users").click()
    wait(driver).until(EC.text_to_be_present_in_element((By.ID, "page-title"), "Users"))
    driver.find_element(By.ID, "nav-orders").click()
    wait(driver).until(EC.text_to_be_present_in_element((By.ID, "page-title"), "Orders"))
    driver.find_element(By.ID, "nav-products").click()
    wait(driver).until(EC.text_to_be_present_in_element((By.ID, "page-title"), "Product Catalogue"))


def test_search_products(driver, base_url):
    driver.get(base_url + "/")
    box = driver.find_element(By.ID, "search-input")
    box.send_keys("mo")
    driver.find_element(By.ID, "search-btn").click()
    wait(driver).until(EC.presence_of_element_located((By.ID, "result-count")))
    names = {e.text for e in driver.find_elements(By.CSS_SELECTOR, "#search-table .product-name")}
    assert names == {"Monitor", "Mouse"}


def test_create_user_workflow(driver, base_url):
    email = f"selenium-{uuid.uuid4().hex[:8]}@test.com"
    driver.get(base_url + "/users")
    driver.find_element(By.ID, "user-name").send_keys("Selenium Tester")
    driver.find_element(By.ID, "user-email").send_keys(email)
    driver.find_element(By.ID, "create-user-btn").click()
    flash = wait(driver).until(EC.presence_of_element_located((By.ID, "flash-success")))
    assert "created with ID" in flash.text
    emails = [e.text for e in driver.find_elements(By.CSS_SELECTOR, ".user-email")]
    assert email in emails


def test_duplicate_user_rejected(driver, base_url):
    email = f"dup-{uuid.uuid4().hex[:8]}@test.com"
    for _ in range(2):
        driver.get(base_url + "/users")
        driver.find_element(By.ID, "user-name").send_keys("Dup User")
        driver.find_element(By.ID, "user-email").send_keys(email)
        driver.find_element(By.ID, "create-user-btn").click()
    flash = wait(driver).until(EC.presence_of_element_located((By.ID, "flash-danger")))
    assert "already registered" in flash.text


def test_place_order_end_to_end(driver, base_url):
    """User -> Product (stock reserve) -> Order: full inter-service workflow."""
    email = f"buyer-{uuid.uuid4().hex[:8]}@test.com"
    driver.get(base_url + "/users")
    driver.find_element(By.ID, "user-name").send_keys("Order Buyer")
    driver.find_element(By.ID, "user-email").send_keys(email)
    driver.find_element(By.ID, "create-user-btn").click()
    wait(driver).until(EC.presence_of_element_located((By.ID, "flash-success")))

    driver.get(base_url + "/")
    stock_before = int(driver.find_elements(By.CSS_SELECTOR, ".product-stock")[2].text)  # Headphones

    driver.get(base_url + "/orders")
    Select(driver.find_element(By.ID, "order-user")).select_by_visible_text(f"Order Buyer ({email})")
    Select(driver.find_element(By.ID, "order-product")).select_by_index(2)
    qty = driver.find_element(By.ID, "order-quantity")
    qty.clear()
    qty.send_keys("2")
    driver.find_element(By.ID, "place-order-btn").click()
    flash = wait(driver).until(EC.presence_of_element_located((By.ID, "flash-success")))
    assert "2 x Headphones" in flash.text
    assert "total $300.00" in flash.text

    driver.get(base_url + "/")
    stock_after = int(driver.find_elements(By.CSS_SELECTOR, ".product-stock")[2].text)
    assert stock_after == stock_before - 2


def test_order_insufficient_stock(driver, base_url):
    driver.get(base_url + "/orders")
    Select(driver.find_element(By.ID, "order-product")).select_by_index(0)
    qty = driver.find_element(By.ID, "order-quantity")
    qty.clear()
    qty.send_keys("100000")
    driver.find_element(By.ID, "place-order-btn").click()
    flash = wait(driver).until(EC.presence_of_element_located((By.ID, "flash-danger")))
    assert "Insufficient stock" in flash.text


def test_version_badge_visible(driver, base_url):
    driver.get(base_url + "/")
    assert driver.find_element(By.ID, "app-version").text.startswith("v")
