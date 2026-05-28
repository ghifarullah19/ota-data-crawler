"""
Tiket.com Hotel Scraper
Scrape hotel room data from tiket.com with multi-date support.
"""
import time
import random
import re
import functools
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any, Callable

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service as ChromeService
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.keys import Keys

from hotel_scraper.utils.utils import (
    parse_price,
    parse_room_size,
    parse_occupancy,
    parse_breakfast_info,
    parse_refund_policy,
    wait_random_selenium as wait_random,
    human_click_selenium as human_click,
    human_type_selenium as human_type,
    safe_click_selenium as safe_click,
    find_element_selenium as find_element,
    find_elements_selenium as find_elements,
    extract_text_selenium as extract_text,
    extract_list_selenium as extract_list,
)

SCHEMA_VERSION = "1.0.0"

# =============================================================================
# DATA PARSING & NORMALIZATION
# =============================================================================
# Note: Parsing functions (parse_price, parse_room_size, parse_occupancy,
# parse_breakfast_info, parse_refund_policy) are now imported from utils.py

def normalize_room_data(raw: Dict) -> Dict:
    labels = raw.get("labels", [])
    breakfast = parse_breakfast_info(labels)
    refund = parse_refund_policy(labels, raw.get("refund_policy"))
    occ = parse_occupancy(raw.get("occupancy", ""))
    
    facilities = raw.get("popular_facilities", [])[:]
    for items in raw.get("other_facilities", {}).values():
        facilities.extend(items)
    
    return {
        "room_index": raw.get("room_index"),
        "room_name": raw.get("room_title"),
        "room_size_sqm": parse_room_size(raw.get("room_size")),
        "bed_type": raw.get("bed_type"),
        "max_adults": occ["max_adults"],
        "max_children": occ["max_children"],
        "occupancy_note": raw.get("occupancy_note"),
        "has_breakfast": breakfast["has_breakfast"],
        "breakfast_pax": breakfast["breakfast_pax"],
        "breakfast_adults": breakfast["breakfast_adults"],
        "breakfast_children": breakfast["breakfast_children"],
        "breakfast_note": breakfast["breakfast_note"],
        "is_refundable": refund["is_refundable"],
        "refund_policy": refund["refund_policy"],
        "price_per_night": parse_price(raw.get("price_per_night")),
        "price_per_night_display": raw.get("price_per_night"),
        "price_after_tax": parse_price(raw.get("price_after_tax")),
        "price_after_tax_display": raw.get("price_after_tax"),
        "facilities": facilities,
        "facilities_by_category": raw.get("other_facilities", {}),
        "special_offers": raw.get("special_for_you", []),
        "labels_raw": labels,
    }

def normalize_output(raw: Dict) -> Dict:
    meta = raw.get("metadata", {})
    rooms = raw.get("room_options", [])
    
    return {
        "schema_version": SCHEMA_VERSION,
        "scraped_at": meta.get("scraped_at"),
        "source": {"ota": meta.get("ota"), "url": meta.get("target_url")},
        "hotel": {"name": meta.get("hotel_name")},
        "search_params": {
            "check_in": meta.get("check_in"),
            "check_out": meta.get("check_out"),
            "rooms": meta.get("occupancy_room"),
            "adults": meta.get("occupancy_adult"),
            "children": meta.get("occupancy_children"),
            "children_ages": meta.get("children_ages", []),
        },
        "rooms": [normalize_room_data(r) for r in rooms],
        "stats": {
            "total_rooms": len(rooms),
            "rooms_with_breakfast": sum(1 for r in rooms if parse_breakfast_info(r.get("labels", []))["has_breakfast"]),
        },
    }

# =============================================================================
# UTILITY FUNCTIONS
# =============================================================================
# Note: Selenium helper functions (wait_random, human_click, human_type,
# safe_click, find_element, find_elements, extract_text, extract_list) are
# now imported from utils.py

def log(level: str, msg: str):
    timestamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{timestamp}][{level}] {msg}")

def retry_operation(max_retries: int = 3, base_delay: float = 1):
    """Retry operation decorator for tiket scraper specific operations."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            delay = base_delay
            for attempt in range(1, max_retries + 1):
                try:
                    return func(*args, **kwargs)
                except Exception as e:
                    log("RETRY", f"{func.__name__} gagal attempt {attempt}/{max_retries}: {e}")
                    if attempt == max_retries:
                        raise
                    time.sleep(delay)
                    delay *= 2
        return wrapper
    return decorator

# =============================================================================
# FORM INTERACTION
# =============================================================================

def select_destination(driver, wait, hotel_name: str) -> bool:
    log("DEBUG", f"Mencari destination input untuk: {hotel_name}")
    try:
        dest_input = wait.until(EC.element_to_be_clickable((By.XPATH, '//div[@data-testid="destination-input"]')))
        safe_click(driver, dest_input)
        log("DEBUG", "Destination input diklik")
        wait_random(1, 2)
        
        search_input = wait.until(EC.element_to_be_clickable((By.XPATH, '//input[@data-testid="destination-search-box"]')))
        search_input.clear()
        human_type(search_input, hotel_name)
        log("DEBUG", f"Mengetik: {hotel_name}")
        wait_random(2, 3)
        
        hotel_part = hotel_name.split(",")[0].strip().lower()
        
        try:
            container = driver.find_element(By.XPATH, '//div[@data-testid="nearby-destination"]')
            for item in container.find_elements(By.XPATH, './/div[contains(@class, "item") or contains(@class, "destination")]'):
                if item.is_displayed() and hotel_part in item.text.lower():
                    safe_click(driver, item)
                    log("INFO", f"Destination dipilih: {item.text[:50]}...")
                    return True
        except Exception:
            pass
        
        try:
            for elem in driver.find_elements(By.XPATH, f'//*[contains(text(), "{hotel_name.split(",")[0].strip()}")]'):
                if elem.is_displayed() and elem.tag_name != "input":
                    safe_click(driver, elem)
                    log("INFO", f"Destination dipilih via text match")
                    return True
        except Exception:
            pass
        
        search_input.send_keys(Keys.ENTER)
        log("INFO", "Destination: fallback ke ENTER key")
        return True
    except Exception as e:
        log("ERROR", f"Gagal select destination: {e}")
        return False

def find_date_button(driver, day: int):
    selector = f'//button[contains(@class, "Day_day") and not(contains(@class, "disabled"))]//span[contains(@class, "Day_day_number") and normalize-space()="{day}"]/ancestor::button[1]'
    try:
        for elem in driver.find_elements(By.XPATH, selector):
            if elem.is_displayed():
                span = elem.find_element(By.XPATH, './/span[contains(@class, "Day_day_number")]')
                if span.text.strip() == str(day):
                    return elem
    except Exception:
        pass
    return None

def select_dates(driver, wait, check_in: str, check_out: str) -> bool:
    log("DEBUG", f"Memilih tanggal: {check_in} -> {check_out}")
    try:
        date_picker = wait.until(EC.element_to_be_clickable((By.XPATH, '//span[@data-testid="date-picker"]')))
        safe_click(driver, date_picker)
        log("DEBUG", "Date picker dibuka")
        wait_random(2, 3)
        
        wait.until(EC.presence_of_element_located((By.XPATH, '//button[contains(@class, "Day_day")]')))
        log("DEBUG", "Calendar muncul")
        
        for day, label in [(datetime.strptime(check_in, "%Y-%m-%d").day, "check-in"), 
                           (datetime.strptime(check_out, "%Y-%m-%d").day, "check-out")]:
            btn = find_date_button(driver, day)
            if btn:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
                wait_random(0.2, 0.4)
                safe_click(driver, btn)
                log("DEBUG", f"Tanggal {label} ({day}) diklik")
                wait_random(0.8, 1.2)
            else:
                log("ERROR", f"Tidak menemukan tanggal {label}: {day}")
                return False
        log("INFO", f"Tanggal dipilih: {check_in} -> {check_out}")
        return True
    except Exception as e:
        log("ERROR", f"Gagal select dates: {e}")
        return False

def select_occupancy(driver, wait, rooms: int = 1, adults: int = 1, children_ages: List[int] = None) -> bool:
    children_ages = children_ages or []
    log("DEBUG", f"Memilih occupancy: {rooms} kamar, {adults} dewasa, {len(children_ages)} anak")
    try:
        trigger = wait.until(EC.element_to_be_clickable((By.XPATH, '//div[@data-testid="rooms-and-guests"]')))
        safe_click(driver, trigger)
        log("DEBUG", "Occupancy picker dibuka")
        wait_random(1, 1.5)
        
        containers = driver.find_elements(By.XPATH, '//div[contains(@class, "QuantityEditor_container")]')
        if len(containers) < 3:
            log("ERROR", f"QuantityEditor containers tidak lengkap: {len(containers)}")
            return False
        
        click_configs = [
            (containers[0], max(0, rooms - 1), "kamar"),
            (containers[1], max(0, adults - rooms), "dewasa"),
            (containers[2], len(children_ages), "anak")
        ]
        
        for container, clicks, label in click_configs:
            if clicks > 0:
                log("DEBUG", f"Klik {clicks}x untuk {label}")
            for _ in range(clicks):
                try:
                    buttons = container.find_elements(By.XPATH, './/button[contains(@class, "QuantityEditor_operation_button")]')
                    if len(buttons) >= 2 and buttons[1].is_enabled():
                        human_click(driver, buttons[1])
                        wait_random(0.3, 0.5)
                except Exception:
                    pass
        
        for idx, age in enumerate(children_ages):
            log("DEBUG", f"Setting umur anak {idx+1}: {age} tahun")
            try:
                cards = driver.find_elements(By.XPATH, '//div[contains(@class, "PickerCardInput_child_age_card")]')
                if idx < len(cards):
                    human_click(driver, cards[idx])
                    wait_random(0.5, 0.8)
                    age_text = "< 1 tahun" if age == 0 else f"{age} tahun"
                    option = find_element(driver, [
                        f'//span[contains(@class, "PickerModal_age_option_text") and normalize-space()="{age_text}"]',
                        f'//div[contains(@class, "PickerModal")]//span[normalize-space()="{age_text}"]'
                    ])
                    if option:
                        human_click(driver, option)
                        log("DEBUG", f"Umur anak {idx+1} dipilih: {age_text}")
            except Exception as e:
                log("WARN", f"Gagal set umur anak {idx+1}: {e}")
        
        selesai = find_element(driver, ['//button[contains(text(), "Selesai")]', '//button[normalize-space()="Selesai"]'])
        if selesai:
            safe_click(driver, selesai)
            log("DEBUG", "Tombol Selesai diklik")
        log("INFO", f"Occupancy dipilih: {rooms} kamar, {adults} dewasa, {len(children_ages)} anak")
        return True
    except Exception as e:
        log("ERROR", f"Gagal select occupancy: {e}")
        return False

# =============================================================================
# NAVIGATION
# =============================================================================

def click_search_button(driver, wait) -> bool:
    log("DEBUG", "Mencari tombol 'Ayo Cari'...")
    try:
        btn = find_element(driver, ['//button[contains(text(), "Ayo Cari")]', '//button[normalize-space()="Ayo Cari"]'])
        if not btn:
            log("ERROR", "Tombol 'Ayo Cari' tidak ditemukan")
            return False
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
        wait_random(0.3, 0.5)
        safe_click(driver, btn)
        log("DEBUG", "Tombol 'Ayo Cari' diklik, menunggu hasil...")
        wait_random(3, 5)
        try:
            wait.until(lambda d: "search" in d.current_url.lower() or "result" in d.current_url.lower())
            log("INFO", f"Navigasi ke halaman hasil: {driver.current_url[:80]}...")
        except Exception:
            log("WARN", "Timeout menunggu halaman hasil")
        return True
    except Exception as e:
        log("ERROR", f"Gagal click search: {e}")
        return False

def click_room_tab(driver, wait) -> bool:
    log("DEBUG", "Mencari tab 'Kamar'...")
    try:
        tab = find_element(driver, [
            '//div[@data-testid="pdp-navigation-tabs-container"]//div[contains(@class, "NavigationTabs_navigation_tab") and descendant::span[normalize-space()="Kamar"]]',
            '//span[normalize-space()="Kamar"]/ancestor::div[contains(@class, "NavigationTabs_navigation_tab")]',
        ], wait)
        if not tab:
            log("ERROR", "Tab 'Kamar' tidak ditemukan")
            return False
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", tab)
        wait_random(0.3, 0.5)
        safe_click(driver, tab)
        log("INFO", "Tab 'Kamar' diklik")
        wait_random(1, 2)
        return True
    except Exception as e:
        log("ERROR", f"Gagal click room tab: {e}")
        return False

def click_room_detail(driver, room_index: int = 0) -> bool:
    log("DEBUG", f"Mencari tombol 'Lihat detail' kamar #{room_index + 1}...")
    try:
        buttons = find_elements(driver, ['//span[normalize-space()="Lihat detail"]/ancestor::button[1]'])
        if room_index >= len(buttons):
            log("ERROR", f"Room index {room_index} out of range (total: {len(buttons)})")
            return False
        btn = buttons[room_index]
        driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
        wait_random(0.3, 0.5)
        safe_click(driver, btn)
        log("DEBUG", f"Modal detail kamar #{room_index + 1} dibuka")
        wait_random(1, 2)
        return True
    except Exception as e:
        log("ERROR", f"Gagal click room detail: {e}")
        return False

def close_detail_modal(driver) -> bool:
    log("DEBUG", "Mencoba menutup modal...")
    try:
        # Method 1: Click backdrop
        backdrop_selectors = [
            '//div[contains(@class, "Drawer_backdrop")]',
            '//div[contains(@class, "Modal_backdrop")]',
            '//div[contains(@class, "Overlay") and contains(@class, "backdrop")]',
            '//div[contains(@class, "RoomDetail")]//div[contains(@class, "backdrop")]',
        ]
        for selector in backdrop_selectors:
            try:
                for backdrop in driver.find_elements(By.XPATH, selector):
                    if backdrop.is_displayed():
                        driver.execute_script("arguments[0].click();", backdrop)
                        log("DEBUG", "Modal ditutup via backdrop click")
                        wait_random(1.5, 2.5)
                        return True
            except Exception:
                continue
        
        # Method 2: Click close button (X)
        log("DEBUG", "Backdrop tidak ditemukan, mencoba close button...")
        close_selectors = [
            '//button[contains(@class, "close") or contains(@aria-label, "close") or contains(@aria-label, "Close")]',
            '//div[contains(@class, "Drawer")]//button[contains(@class, "IconButton")]',
            '//*[contains(@class, "close-button") or contains(@class, "CloseButton")]',
        ]
        for selector in close_selectors:
            try:
                btn = driver.find_element(By.XPATH, selector)
                if btn.is_displayed():
                    driver.execute_script("arguments[0].click();", btn)
                    log("DEBUG", "Modal ditutup via close button")
                    wait_random(1.5, 2.5)
                    return True
            except Exception:
                continue
        
        # Method 3: Click outside modal (coordinate click)
        log("DEBUG", "Close button tidak ditemukan, mencoba click di luar modal...")
        try:
            driver.execute_script("document.elementFromPoint(10, 10).click();")
            log("DEBUG", "Modal ditutup via coordinate click (10, 10)")
            wait_random(1.5, 2.5)
            return True
        except Exception:
            pass
        
        # Method 4: ESC key
        log("DEBUG", "Coordinate click gagal, mencoba ESC key...")
        driver.find_element(By.TAG_NAME, 'body').send_keys(Keys.ESCAPE)
        log("DEBUG", "Modal ditutup via ESC key")
        wait_random(1.5, 2.5)
        return True
    except Exception as e:
        log("ERROR", f"Gagal menutup modal: {e}")
        return False

def scroll_to_room_section(driver) -> bool:
    log("DEBUG", "Scroll ke section 'Tipe Kamar dan Harga'...")
    try:
        for selector in ['//h2[contains(text(), "Tipe Kamar dan Harga")]', '//div[contains(@class, "SearchBarDesktop")]']:
            try:
                elem = driver.find_element(By.XPATH, selector)
                if elem.is_displayed():
                    driver.execute_script("arguments[0].scrollIntoView({block: 'start', behavior: 'smooth'});", elem)
                    wait_random(1, 1.5)
                    driver.execute_script("window.scrollBy(0, -100);")
                    log("DEBUG", "Berhasil scroll ke section kamar")
                    return True
            except Exception:
                continue
        driver.execute_script("window.scrollTo(0, 0);")
        log("DEBUG", "Fallback: scroll ke atas halaman")
        return True
    except Exception as e:
        log("ERROR", f"Gagal scroll: {e}")
        return False

def change_dates_inline(driver, wait, check_in: str, check_out: str) -> bool:
    log("DEBUG", f"Mengubah tanggal inline: {check_in} -> {check_out}")
    try:
        date_clicked = False
        for selector in ['//span[contains(@class, "SearchBarDesktop_text_input") and contains(text(), "malam")]',
                         '//span[contains(@class, "SearchBarDesktop_full_text")]']:
            try:
                elem = driver.find_element(By.XPATH, selector)
                if elem.is_displayed():
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", elem)
                    wait_random(0.3, 0.5)
                    safe_click(driver, elem)
                    log("DEBUG", "Date section diklik")
                    wait_random(1.5, 2)
                    date_clicked = True
                    break
            except Exception:
                continue
        
        if not date_clicked:
            log("ERROR", "Date section tidak ditemukan")
            return False
        
        try:
            wait.until(EC.presence_of_element_located((By.XPATH, '//button[contains(@class, "Day_day")]')))
            log("DEBUG", "Calendar inline muncul")
        except Exception:
            log("ERROR", "Calendar inline tidak muncul")
            return False
        
        check_in_day = datetime.strptime(check_in, "%Y-%m-%d").day
        check_out_day = datetime.strptime(check_out, "%Y-%m-%d").day
        
        for day, label in [(check_in_day, "check-in"), (check_out_day, "check-out")]:
            btn = find_date_button(driver, day)
            if btn:
                driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", btn)
                wait_random(0.2, 0.4)
                safe_click(driver, btn)
                log("DEBUG", f"Tanggal {label} ({day}) diklik")
                wait_random(0.8, 1.2)
            else:
                log("ERROR", f"Tanggal {label} ({day}) tidak ditemukan")
                return False
        
        ubah = find_element(driver, ['//button[normalize-space()="Ubah"]', '//button[contains(text(), "Ubah")]'], wait)
        if ubah:
            driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", ubah)
            wait_random(0.3, 0.5)
            safe_click(driver, ubah)
            log("INFO", f"Tanggal diubah: {check_in} -> {check_out}")
            wait_random(2, 3)
            return True
        log("ERROR", "Tombol 'Ubah' tidak ditemukan")
        return False
    except Exception as e:
        log("ERROR", f"Gagal change dates inline: {e}")
        return False

# =============================================================================
# SCRAPING
# =============================================================================

# Config untuk scrape room fields - ambil yang tampil, tidak filter by text eksplisit
ROOM_FIELD_CONFIG = {
    "room_title": ([
        '//span[contains(@class, "Text_size_h2")]',
        '//h2[contains(@class, "Text")]',
        '//div[contains(@class, "RoomDetailMainContent")]//span[contains(@class, "Text_weight_bold")]',
    ], None),
    "room_size": ([
        '//span[contains(text(), "m²")]',
        '//span[contains(text(), "m2")]',
    ], lambda t: "m" in t.lower()),
    "occupancy": ([
        '//span[contains(text(), "Dewasa")]',
        '//span[contains(text(), "Tamu")]',
        '//span[contains(text(), "Maks")]',
    ], None),
    "occupancy_note": ([
        '//span[contains(@class, "Text_variant_alert")]',
        '//span[contains(@class, "alert")]',
    ], None),
    "bed_type": ([
        '//span[contains(@class, "Text")][contains(text(), "Double") or contains(text(), "Twin") or contains(text(), "King") or contains(text(), "Queen") or contains(text(), "Single") or contains(text(), "Bunk")]',
    ], None),
    "refund_policy": ([
        '//span[contains(text(), "refund") or contains(text(), "Refund")]',
        '//span[contains(text(), "reschedule") or contains(text(), "Reschedule")]',
        '//span[contains(text(), "Tidak bisa refund")]',
    ], None),
}

def scrape_room_labels(driver) -> List[str]:
    labels, breakfast_label = [], None
    log("DEBUG", "Scraping labels dari modal...")
    
    try:
        modal = None
        for selector in ['//div[contains(@class, "Drawer_drawer") and contains(@class, "open")]',
                         '//div[contains(@class, "RoomDetailMainContent")]']:
            try:
                for m in driver.find_elements(By.XPATH, selector):
                    if m.is_displayed():
                        modal = m
                        log("DEBUG", "Modal container ditemukan")
                        break
                if modal:
                    break
            except Exception:
                continue
        
        if not modal:
            log("WARN", "Modal tidak ditemukan, fallback ke body")
            modal = driver.find_element(By.TAG_NAME, 'body')
        
        for selector in ['.//div[contains(@class, "Label_label")]', './/div[contains(@class, "Badge")]']:
            try:
                for elem in modal.find_elements(By.XPATH, selector):
                    if not elem.is_displayed() or elem.size['width'] <= 0:
                        continue
                    text = elem.text.strip()
                    if not text or len(text) < 2:
                        continue
                    
                    lower = text.lower()
                    if "sarapan" in lower:
                        if breakfast_label is None:
                            breakfast_label = text
                            log("DEBUG", f"Breakfast label: {text}")
                        continue
                    
                    if any(k in lower for k in ["kamar", "refund", "reschedule", "pemesanan", "terakhir"]):
                        if text not in labels:
                            labels.append(text)
                            log("DEBUG", f"Label: {text}")
            except Exception:
                continue
        
        if breakfast_label:
            labels.append(breakfast_label)
        
        log("DEBUG", f"Total labels: {len(labels)}")
    except Exception as e:
        log("ERROR", f"Gagal scrape labels: {e}")
    
    return labels

def scrape_prices(driver) -> Dict[str, str]:
    result = {}
    log("DEBUG", "Scraping harga...")
    
    price_text = extract_text(driver, ['//div[contains(@class, "Text_variant_price")]'], lambda t: "IDR" in t.upper())
    if price_text:
        match = re.search(r'IDR\s*[\d\.,]+', price_text, re.IGNORECASE)
        if match:
            result["price_per_night"] = match.group(0).strip()
            log("DEBUG", f"Harga per malam: {result['price_per_night']}")
    
    tax_text = extract_text(driver, ['//span[contains(text(), "pajak")]'], lambda t: "IDR" in t.upper())
    if tax_text:
        match = re.search(r'IDR\s*[\d\.,]+', tax_text, re.IGNORECASE)
        if match:
            result["price_after_tax"] = match.group(0).strip()
            log("DEBUG", f"Harga setelah pajak: {result['price_after_tax']}")
    
    return result

def scrape_other_facilities(driver) -> Dict[str, List[str]]:
    result = {}
    try:
        for item in driver.find_elements(By.XPATH, '//div[@data-testid="other-facility-content-item"]'):
            if not item.is_displayed():
                continue
            try:
                heading = item.find_element(By.XPATH, './/span[contains(@class, "Text_weight_bold")]')
                category = heading.text.strip()
                if category:
                    details = [e.text.strip() for e in item.find_elements(By.XPATH, './/div[@data-testid="other-facility-detail-content"]//p') if e.text.strip()]
                    if details:
                        result[category] = details
                        log("DEBUG", f"Fasilitas {category}: {len(details)} item")
            except Exception:
                continue
    except Exception:
        pass
    return result

def scrape_room_overview(driver, wait) -> Optional[Dict]:
    log("DEBUG", "Scraping room overview...")
    try:
        wait_random(1, 2)
        room_data = {}
        
        for field, (selectors, filter_fn) in ROOM_FIELD_CONFIG.items():
            value = extract_text(driver, selectors, filter_fn)
            if value:
                room_data[field] = value
                log("DEBUG", f"  {field}: {value[:50]}..." if len(str(value)) > 50 else f"  {field}: {value}")
        
        labels = scrape_room_labels(driver)
        if labels:
            room_data["labels"] = labels
        
        modal = find_element(driver, ['//div[contains(@class, "RoomDetailMainContent_room_info_container")]',
                                       '//div[contains(@class, "RoomDetailMainContent")]'])
        if modal:
            log("DEBUG", "Scrolling modal untuk load content...")
            for _ in range(3):
                driver.execute_script("arguments[0].scrollTop += 300;", modal)
                wait_random(0.3, 0.5)
            
            special = extract_list(driver, ['//span[contains(@class, "ValueAddedNudge_content_text")]'])
            if special:
                room_data["special_for_you"] = special
                log("DEBUG", f"Special offers: {len(special)} item")
            
            for _ in range(10):
                driver.execute_script("var el = arguments[0]; el.scrollTop = el.scrollHeight;", modal)
                wait_random(0.5, 0.8)
        
        exclude = ["total", "kamar", "malam", "poin", "refund", "idr", "pajak", "pesan"]
        facilities = extract_list(driver, ['//div[@data-testid="popular-facility-item"]//span[contains(@class, "Text_variant_lowEmphasis")]'], exclude_kw=exclude)
        if facilities:
            room_data["popular_facilities"] = facilities
            log("DEBUG", f"Popular facilities: {len(facilities)} item")
        
        other_facilities = scrape_other_facilities(driver)
        if other_facilities:
            room_data["other_facilities"] = other_facilities
        
        room_data.update(scrape_prices(driver))
        
        log("INFO", f"Room data: {room_data.get('room_title', 'N/A')[:40]}... | {room_data.get('price_per_night', 'N/A')}")
        return room_data if room_data else None
    except Exception as e:
        log("ERROR", f"Gagal scrape room: {e}")
        return None

def scrape_rooms_on_page(driver, wait) -> List[Dict]:
    rooms_data = []
    try:
        buttons = find_elements(driver, ['//span[normalize-space()="Lihat detail"]/ancestor::button[1]'])
        total = len(buttons)
        log("INFO", f"=== Ditemukan {total} kamar ===")
        
        for idx in range(total):
            log("INFO", f"")
            log("INFO", f">>> Scraping Kamar {idx + 1}/{total} <<<")
            if click_room_detail(driver, idx):
                room_data = scrape_room_overview(driver, wait)
                if room_data:
                    room_data["room_index"] = idx + 1
                    rooms_data.append(room_data)
                    log("INFO", f"✓ Kamar {idx + 1} berhasil discrape")
                else:
                    log("WARN", f"✗ Kamar {idx + 1} gagal discrape")
                wait_random(1.5, 2.5)
                close_detail_modal(driver)
                wait_random(1, 2)
            else:
                log("ERROR", f"✗ Gagal membuka detail kamar {idx + 1}")
        
        log("INFO", f"")
        log("INFO", f"=== Selesai: {len(rooms_data)}/{total} kamar berhasil ===")
    except Exception as e:
        log("ERROR", f"Error scrape rooms: {e}")
    return rooms_data

# =============================================================================
# MAIN SCRAPER FUNCTIONS
# =============================================================================

def setup_driver(headless: bool = True):
    log("DEBUG", f"Setup Chrome driver (headless={headless})...")
    options = Options()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--window-size=1920,1080")
    options.add_argument("--disable-gpu")
    options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    
    service = ChromeService(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
            Object.defineProperty(navigator, 'platform', { get: () => 'Win32' });
            Object.defineProperty(navigator, 'languages', { get: () => ['id-ID', 'id', 'en-US', 'en'] });
        """
    })
    driver.set_page_load_timeout(30)
    log("DEBUG", "Chrome driver ready")
    
    return driver

def create_output_data(hotel_name: str, target_url: str, check_in: str, check_out: str,
                       occupancy_room: int, occupancy_adult: int, children_ages: List[int]) -> Dict:
    return {
        "metadata": {
            "ota": "tiket",
            "hotel_name": hotel_name,
            "target_url": target_url,
            "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "check_in": check_in,
            "check_out": check_out,
            "occupancy_adult": occupancy_adult,
            "occupancy_room": occupancy_room,
            "occupancy_children": len(children_ages),
            "children_ages": children_ages,
        },
        "room_options": [],
    }

def scrape_tiket_single_date(target_url: str, hotel_name: str, check_in: str, check_out: str, 
                 occupancy_room: int, occupancy_adult: int, children_ages: List[int], 
                 headless: bool = True, logger=None) -> Dict:
    """Scrape hotel dari Tiket.com (single date)."""
    log("INFO", "=" * 60)
    log("INFO", f"TIKET.COM SCRAPER - Single Date")
    log("INFO", f"Hotel: {hotel_name}")
    log("INFO", f"Tanggal: {check_in} -> {check_out}")
    log("INFO", f"Occupancy: {occupancy_room} kamar, {occupancy_adult} dewasa, {len(children_ages)} anak")
    log("INFO", "=" * 60)
    
    output_data = create_output_data(hotel_name, target_url, check_in, check_out, occupancy_room, occupancy_adult, children_ages)
    driver = None

    try:
        if logger:
            logger.log_start(url=target_url)

        driver = setup_driver(headless)
        wait = WebDriverWait(driver, 20)
        
        log("INFO", f"Navigating to {target_url}")
        driver.get(target_url)
        wait_random(2, 4)

        log("INFO", "--- Form Interaction ---")
        dest_ok = select_destination(driver, wait, hotel_name)
        dates_ok = select_dates(driver, wait, check_in, check_out)
        occ_ok = select_occupancy(driver, wait, occupancy_room, occupancy_adult, children_ages)
        
        log("INFO", f"Form status: destination={dest_ok}, dates={dates_ok}, occupancy={occ_ok}")
        
        if click_search_button(driver, wait) and click_room_tab(driver, wait):
            log("INFO", "--- Scraping Rooms ---")
            output_data["room_options"] = scrape_rooms_on_page(driver, wait)

        if logger:
            logger.log_end(url=target_url, success=len(output_data["room_options"]) > 0)

        if not headless:
            time.sleep(10)

    except Exception as e:
        log("ERROR", f"Gagal scrape Tiket: {e}")
        if logger:
            logger.log_error(f"Tiket scraping failed: {e}", url=target_url, error_type=type(e).__name__)
    finally:
        if driver:
            driver.quit()
            log("DEBUG", "Browser ditutup")

    log("INFO", f"Total rooms scraped: {len(output_data['room_options'])}")
    return normalize_output(output_data)

def scrape_tiket_multi_dates(target_url: str, hotel_name: str, start_date: str, end_date: str,
                              occupancy_room: int, occupancy_adult: int, children_ages: List[int],
                              headless: bool = True, logger=None, save_callback=None) -> List[Dict]:
    """Scrape hotel dari Tiket.com untuk multiple dates dalam satu sesi browser."""
    all_results = []
    
    start_obj = datetime.strptime(start_date, "%Y-%m-%d")
    end_obj = datetime.strptime(end_date, "%Y-%m-%d")
    total_nights = (end_obj - start_obj).days
    
    if total_nights <= 0:
        log("ERROR", "End date harus lebih besar dari start date!")
        return all_results
    
    log("INFO", "=" * 60)
    log("INFO", f"TIKET.COM SCRAPER - Multi Date")
    log("INFO", f"Hotel: {hotel_name}")
    log("INFO", f"Periode: {start_date} -> {end_date} ({total_nights} malam)")
    log("INFO", f"Occupancy: {occupancy_room} kamar, {occupancy_adult} dewasa, {len(children_ages)} anak")
    log("INFO", "=" * 60)
    
    driver = None
    try:
        if logger:
            logger.log_start(url=target_url)

        driver = setup_driver(headless)
        wait = WebDriverWait(driver, 20)
        
        log("INFO", f"Navigating to {target_url}")
        driver.get(target_url)
        wait_random(2, 4)
        
        for night_idx in range(total_nights):
            check_in = start_obj + timedelta(days=night_idx)
            check_out = check_in + timedelta(days=1)
            check_in_str, check_out_str = check_in.strftime("%Y-%m-%d"), check_out.strftime("%Y-%m-%d")
            
            log("INFO", "")
            log("INFO", "#" * 60)
            log("INFO", f"# MALAM {night_idx + 1}/{total_nights}: {check_in_str} -> {check_out_str}")
            log("INFO", "#" * 60)
            
            output_data = create_output_data(hotel_name, target_url, check_in_str, check_out_str, occupancy_room, occupancy_adult, children_ages)
            
            if night_idx == 0:
                log("INFO", "--- First Night: Form Interaction ---")
                dest_ok = select_destination(driver, wait, hotel_name)
                dates_ok = select_dates(driver, wait, check_in_str, check_out_str)
                occ_ok = select_occupancy(driver, wait, occupancy_room, occupancy_adult, children_ages)
                
                log("INFO", f"Form status: destination={dest_ok}, dates={dates_ok}, occupancy={occ_ok}")
                
                if not click_search_button(driver, wait):
                    log("ERROR", "Search gagal, skip malam ini")
                    all_results.append(normalize_output(output_data))
                    continue
                
                click_room_tab(driver, wait)
            else:
                log("INFO", "--- Changing Dates ---")
                scroll_to_room_section(driver)
                wait_random(1, 1.5)
                
                if not change_dates_inline(driver, wait, check_in_str, check_out_str):
                    log("WARN", "Gagal mengubah tanggal, refreshing page...")
                    driver.refresh()
                    wait_random(3, 4)
                    continue
                
                wait_random(2, 3)
            
            log("INFO", "--- Scraping Rooms ---")
            output_data["room_options"] = scrape_rooms_on_page(driver, wait)
            all_results.append(normalize_output(output_data))
            
            if save_callback:
                save_callback(all_results)
                log("DEBUG", "Data saved via callback")
            
            log("INFO", f"Malam {night_idx + 1} selesai: {len(output_data['room_options'])} kamar")
            
            if night_idx < total_nights - 1:
                wait_random(2, 3)
        
        log("INFO", "")
        log("INFO", "=" * 60)
        log("INFO", f"MULTI-DATE SCRAPING SELESAI")
        log("INFO", f"Total: {len(all_results)} malam")
        for i, r in enumerate(all_results):
            log("INFO", f"  Malam {i+1}: {r['stats']['total_rooms']} kamar")
        log("INFO", "=" * 60)
        
        if logger:
            logger.log_end(url=target_url, success=len(all_results) > 0)

        if not headless:
            time.sleep(10)

    except Exception as e:
        log("ERROR", f"Gagal scrape Tiket multi-date: {e}")
        if logger:
            logger.log_error(f"Tiket multi-date scraping failed: {e}", url=target_url, error_type=type(e).__name__)
    finally:
        if driver:
            driver.quit()
            log("DEBUG", "Browser ditutup")

    return all_results


# =============================================================================
# WRAPPER FUNCTION FOR MAIN.PY
# =============================================================================

def scrape_tiket(tasks: List[Dict], headless: bool = True, logger=None) -> Dict[str, List[Dict]]:
    """
    Wrapper function untuk menangani tasks list dari main.py.
    
    Args:
        tasks: List of task dictionaries, each containing:
            - hotel_name: str
            - base_url: str
            - dates: List[Dict] with 'check_in' and 'check_out' keys
            - config: Dict with 'rooms', 'adults', 'children' keys
            - key: str (hotel key)
        headless: bool, headless mode
        logger: optional logger object
    
    Returns:
        Dict[str, List[Dict]]: Dictionary dengan hotel_key sebagai key dan list of results sebagai value
    """
    results = {}
    
    for task in tasks:
        hotel_key = task.get("key", "unknown")
        hotel_name = task.get("hotel_name", "")
        base_url = task.get("base_url", "")
        dates = task.get("dates", [])
        config = task.get("config", {})
        
        occupancy_room = config.get("rooms", 1)
        occupancy_adult = config.get("adults", 1)
        children_ages = config.get("children", [])
        
        if not dates:
            log("WARN", f"Task untuk {hotel_key} tidak memiliki dates, skip")
            results[hotel_key] = []
            continue
        
        log("INFO", f"Memproses task untuk hotel: {hotel_key} ({hotel_name})")
        log("INFO", f"Total dates: {len(dates)}")
        
        # Jika hanya 1 date, gunakan scrape_tiket single date
        if len(dates) == 1:
            date_info = dates[0]
            check_in = date_info.get("check_in")
            check_out = date_info.get("check_out")
            
            result = scrape_tiket_single_date(
                target_url=base_url,
                hotel_name=hotel_name,
                check_in=check_in,
                check_out=check_out,
                occupancy_room=occupancy_room,
                occupancy_adult=occupancy_adult,
                children_ages=children_ages,
                headless=headless,
                logger=logger
            )
            results[hotel_key] = [result]
        else:
            # Jika multiple dates, gunakan scrape_tiket_multi_dates
            # Ambil start_date dari date pertama dan end_date dari date terakhir
            first_date = dates[0].get("check_in")
            last_date = dates[-1].get("check_out")
            
            result_list = scrape_tiket_multi_dates(
                target_url=base_url,
                hotel_name=hotel_name,
                start_date=first_date,
                end_date=last_date,
                occupancy_room=occupancy_room,
                occupancy_adult=occupancy_adult,
                children_ages=children_ages,
                headless=headless,
                logger=logger
            )
            results[hotel_key] = result_list
    
    return results
