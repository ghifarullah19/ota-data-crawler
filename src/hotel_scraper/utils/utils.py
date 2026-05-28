import time
import random
import functools
import re
from typing import List, Optional, Dict, Any, Callable
import hotel_scraper.log.logger as logger

logger = logger.ScraperLogger()


def apply_stealth(page):
    page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    page.add_init_script(
        """
        window.chrome = {
            runtime: {},
            loadTimes: function() {},
            csi: function() {},
            app: {}
        };
    """
    )
    page.add_init_script(
        """
        Object.defineProperty(navigator, 'plugins', {
            get: () => [1, 2, 3, 4, 5]
        });
    """
    )
    page.add_init_script(
        """
        Object.defineProperty(navigator, 'languages', {
            get: () => ['id-ID', 'id', 'en-US', 'en']
        });
    """
    )
    page.add_init_script(
        """
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications' ?
            Promise.resolve({ state: 'granted' }) :
            originalQuery(parameters)
        );
    """
    )


def retry_operation(max_retries=3, base_delay=1, allowed_exceptions=(Exception,)):
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            delay = base_delay
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except allowed_exceptions as e:
                    logger.log_warning(f"[RETRY] {func.__name__} gagal di attempt {attempt}: {e}")

                    if attempt == max_retries:
                        logger.log_error(f"[FAILED] {func.__name__} gagal setelah {max_retries} percobaan.")
                        raise e

                    time.sleep(delay)
                    delay *= 2

        return wrapper

    return decorator


@retry_operation(max_retries=3, base_delay=2)
def safe_goto(page, url, **kwargs):
    page.goto(url, **kwargs)


@retry_operation(max_retries=3, base_delay=1)
def human_type(page, locator, text):
    locator.hover()
    page.wait_for_timeout(random.randint(200, 500))
    locator.click()

    locator.fill("")

    for char in text:
        page.keyboard.type(char)
        page.wait_for_timeout(random.randint(50, 150))


@retry_operation(max_retries=3, base_delay=1)
def human_click(page, locator):
    try:
        box = locator.bounding_box()
        if box:
            x = box["x"] + box["width"] / 2 + random.uniform(-10, 10)
            y = box["y"] + box["height"] / 2 + random.uniform(5, 5)
            page.mouse.move(x, y, steps=random.randint(5, 15))
        else:
            locator.hover()

        page.wait_for_timeout(random.randint(300, 700))
        locator.click(delay=random.randint(50, 150))
    except Exception as e:
        logger.log_warning(f"Gagal human click dengan mouse, fallback ke klik biasa: {e}")
        locator.click()


def human_scroll(page):
    logger.log_debug("Memulai human scrolling...")

    last_height = page.evaluate("document.body.scrollHeight")
    current_scroll = 0
    consecutive_no_change = 0

    page.mouse.wheel(0, 300)
    time.sleep(2)

    while True:
        scroll_amount = random.randint(400, 800)
        page.mouse.wheel(0, scroll_amount)
        current_scroll += scroll_amount

        time.sleep(random.uniform(3.0, 5.0))

        if random.random() < 0.2:
            page.mouse.wheel(0, -random.randint(150, 300))
            time.sleep(random.uniform(1.0, 1.5))

        new_height = page.evaluate("document.body.scrollHeight")

        if new_height == last_height:
            consecutive_no_change += 1
            if consecutive_no_change >= 2:
                logger.log_debug("Halaman mentok, menunggu 5 detik jika loading lambat...")
                time.sleep(5)
                new_height = page.evaluate("document.body.scrollHeight")

                if new_height == last_height:
                    logger.log_debug("Sampai dasar halaman.")
                    break
            else:
                page.mouse.move(random.randint(100, 500), random.randint(100, 500))
        else:
            consecutive_no_change = 0
            last_height = new_height

        if current_scroll > 30000:
            break


# =============================================================================
# DATA PARSING FUNCTIONS (Framework-agnostic)
# =============================================================================


def parse_price(price_str: str) -> Optional[int]:
    """Parse price string to integer, removing all non-digit characters."""
    if not price_str:
        return None
    try:
        return int(re.sub(r"[^\d]", "", price_str)) or None
    except (ValueError, TypeError):
        return None


def parse_room_size(size_str: str) -> Optional[float]:
    """Parse room size string to float (in square meters)."""
    if not size_str:
        return None
    match = re.search(r"([\d.]+)\s*m", size_str)
    return float(match.group(1)) if match else None


def parse_occupancy(occ_str: str) -> Dict[str, int]:
    """Parse occupancy string to extract max adults and children."""
    result = {"max_adults": None, "max_children": None}
    if occ_str:
        adult = re.search(r"(\d+)\s*Dewasa", occ_str, re.IGNORECASE)
        child = re.search(r"(\d+)\s*Anak", occ_str, re.IGNORECASE)
        if adult:
            result["max_adults"] = int(adult.group(1))
        if child:
            result["max_children"] = int(child.group(1))
    return result


def parse_breakfast_info(labels: List[str]) -> Dict[str, Any]:
    """Parse breakfast information from labels list."""
    result = {
        "has_breakfast": False,
        "breakfast_pax": 0,
        "breakfast_adults": 0,
        "breakfast_children": 0,
        "breakfast_note": None,
    }

    for label in labels:
        lower = label.lower()
        if "sarapan" not in lower:
            continue

        if any(neg in lower for neg in ["tidak tersedia", "tanpa", "no breakfast"]):
            result["breakfast_note"] = label
            continue

        if "(" in label or re.search(r"\d", label):
            result["has_breakfast"] = True
            result["breakfast_note"] = label

            pax = re.search(r"(\d+)\s*pax", lower)
            adult = re.search(r"(\d+)\s*dewasa", lower)
            child = re.search(r"(\d+)\s*anak", lower)

            if pax:
                result["breakfast_pax"] = int(pax.group(1))
            if adult:
                result["breakfast_adults"] = int(adult.group(1))
            if child:
                result["breakfast_children"] = int(child.group(1))
            if result["breakfast_pax"] == 0:
                result["breakfast_pax"] = result["breakfast_adults"] + result["breakfast_children"]
            break

    return result


def parse_refund_policy(labels: List[str], refund_str: str = None) -> Dict[str, Any]:
    """Parse refund policy information from labels or refund string."""
    result = {"is_refundable": False, "refund_policy": None}

    for label in labels:
        lower = label.lower()
        if "refund" in lower or "reschedule" in lower:
            result["is_refundable"] = not ("non" in lower or "tidak" in lower)
            result["refund_policy"] = label
            break

    if refund_str:
        result["refund_policy"] = refund_str
        result["is_refundable"] = not ("non" in refund_str.lower() or "tidak" in refund_str.lower())

    return result


# =============================================================================
# SELENIUM HELPER FUNCTIONS
# =============================================================================


def wait_random_selenium(min_sec: float = 0.3, max_sec: float = 0.6):
    """Random wait for Selenium operations."""
    time.sleep(random.uniform(min_sec, max_sec))


def human_click_selenium(driver, element):
    """Human-like click using ActionChains for Selenium."""
    from selenium.webdriver.common.action_chains import ActionChains

    ActionChains(driver).move_to_element(element).pause(random.uniform(0.3, 0.8)).click().perform()


def human_type_selenium(element, text: str):
    """Human-like typing for Selenium elements."""
    for char in text:
        element.send_keys(char)
        time.sleep(random.uniform(0.07, 0.22))


@retry_operation(max_retries=4, base_delay=1)
def safe_click_selenium(driver, element):
    """Safe click with retry for Selenium elements."""
    from selenium.webdriver.common.action_chains import ActionChains

    ActionChains(driver).move_by_offset(random.randint(1, 5), random.randint(1, 5)).perform()
    wait_random_selenium(0.05, 0.15)
    human_click_selenium(driver, element)


def find_element_selenium(driver, selectors: List[str], wait_obj=None, must_display: bool = True) -> Optional[Any]:
    """Find element using multiple selector strategies for Selenium."""
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC

    for selector in selectors:
        try:
            elem = (
                wait_obj.until(EC.element_to_be_clickable((By.XPATH, selector)))
                if wait_obj
                else driver.find_element(By.XPATH, selector)
            )
            if not must_display or (elem.is_displayed() and elem.is_enabled()):
                return elem
        except Exception:
            continue
    return None


def find_elements_selenium(driver, selectors: List[str]) -> List[Any]:
    """Find elements using multiple selector strategies for Selenium."""
    from selenium.webdriver.common.by import By

    for selector in selectors:
        try:
            elems = driver.find_elements(By.XPATH, selector)
            if elems:
                return elems
        except Exception:
            continue
    return []


def extract_text_selenium(driver, selectors: List[str], filter_fn: Callable = None) -> Optional[str]:
    """Extract text from element using multiple selector strategies for Selenium."""
    from selenium.webdriver.common.by import By

    for selector in selectors:
        try:
            for elem in driver.find_elements(By.XPATH, selector):
                if elem.is_displayed():
                    text = elem.text.strip()
                    if text and (filter_fn is None or filter_fn(text)):
                        return text
        except Exception:
            continue
    return None


def extract_list_selenium(
    driver, selectors: List[str], filter_fn: Callable = None, exclude_kw: List[str] = None
) -> List[str]:
    """Extract list of texts from elements using multiple selector strategies for Selenium."""
    from selenium.webdriver.common.by import By

    results, exclude_kw = [], exclude_kw or []
    for selector in selectors:
        try:
            for elem in driver.find_elements(By.XPATH, selector):
                if elem.is_displayed():
                    text = elem.text.strip()
                    if text and len(text) > 1 and not any(kw in text.lower() for kw in exclude_kw):
                        if (filter_fn is None or filter_fn(text)) and text not in results:
                            results.append(text)
            if results:
                break
        except Exception:
            continue
    return results
