import os
import time
import random
from datetime import datetime
from playwright.sync_api import sync_playwright

import hotel_scraper.log.logger as logger
from hotel_scraper.utils.utils import safe_goto, apply_stealth, human_type, human_click, human_scroll

logger = logger.ScraperLogger()


def select_date_with_navigation(page, date_str):
    ID_MONTHS = {
        1: "Januari",
        2: "Februari",
        3: "Maret",
        4: "April",
        5: "Mei",
        6: "Juni",
        7: "Juli",
        8: "Agustus",
        9: "September",
        10: "Oktober",
        11: "November",
        12: "Desember",
    }

    target_date = datetime.strptime(date_str, "%Y-%m-%d")
    target_month_name = ID_MONTHS[target_date.month]
    target_year = target_date.year

    target_caption = f"{target_month_name} {target_year}"
    logger.log_debug(f"Mencari bulan: {target_caption}")

    for _ in range(12):
        date_locator = page.locator(f"div.DayPicker-Caption:has-text('{target_caption}')").first
        if date_locator.is_visible():
            logger.log_debug(f"Bulan {target_caption} ditemukan.")
            break
        else:
            current_caption_locator = page.locator("div.DayPicker-Caption").first
            if current_caption_locator.is_visible():
                current_caption = current_caption_locator.inner_text().strip()
                logger.log_debug(f"Bulan saat ini di halaman: {current_caption}")

                current_parts = current_caption.split()
                if len(current_parts) == 2:
                    current_month_name = current_parts[0]
                    current_year = int(current_parts[1])

                    current_month = next((k for k, v in ID_MONTHS.items() if v == current_month_name), None)

                    if current_month:
                        current_date = datetime(current_year, current_month, 1)
                        target_first_day = datetime(target_year, target_date.month, 1)

                        if current_date > target_first_day:
                            logger.log_debug(f"Bulan {target_caption} lebih dulu. Klik Prev...")
                            prev_btn = page.locator("button[aria-label='Previous Month']").first
                            if not prev_btn.is_visible():
                                prev_btn = page.locator("button[data-selenium='calendar-prev-month-button']").first

                            if prev_btn.is_visible():
                                human_click(page, prev_btn)
                                time.sleep(1)
                            else:
                                logger.log_warning("Tombol Prev Month tidak ketemu!")
                                break
                        else:
                            logger.log_debug(f"Bulan {target_caption} belum terlihat. Klik Next...")
                            next_btn = page.locator("button[aria-label='Next Month']").first
                            if not next_btn.is_visible():
                                next_btn = page.locator("button[data-selenium='calendar-next-month-button']").first

                            if next_btn.is_visible():
                                human_click(page, next_btn)
                                time.sleep(1)
                            else:
                                logger.log_warning("Tombol Next Month tidak ketemu!")
                                break
                    else:
                        logger.log_warning(f"Tidak bisa parse bulan: {current_month_name}")
                        break
            else:
                logger.log_warning("Tidak bisa ambil caption bulan saat ini!")
                break

    date_btn = page.locator(f"[data-selenium-date='{date_str}']").first
    if date_btn.is_visible():
        human_click(page, date_btn)
        logger.log_debug(f"Tanggal {date_str} diklik.")
    else:
        logger.log_error(f"Tanggal {date_str} tidak dapat diklik (mungkin sold out atau disabled).")


def scrape_agoda(tasks, headless=False):
    all_results = {}

    user_data_dir = os.path.join(os.getcwd(), "bot_profile/chrome_bot_profile_agoda")

    with sync_playwright() as p:
        browser_args = [
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
            "--disable-infobars",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--window-size=1920,1080",
            "--no-first-run",
            "--no-default-browser-check",
            "--password-store=basic",
        ]

        context = p.chromium.launch_persistent_context(
            user_data_dir=user_data_dir,
            headless=headless,
            channel="chrome",
            args=browser_args,
            viewport={"width": 1366, "height": 768},
            locale="id-ID",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36",
            timeout=60000,
        )

        page = context.pages[0] if context.pages else context.new_page()
        apply_stealth(page)

        for task in tasks:
            hotel_name = task["hotel_name"]
            dates = task["dates"]
            occupancy_room = task["config"]["rooms"]
            occupancy_adult = task["config"]["adults"]
            children_ages = task["config"]["children"]
            hotel_results = []

            base_url = task["base_url"].split("?")[0]

            logger.log_info(f"=== MEMPROSES HOTEL: {hotel_name} ===")

            if "agoda.com" not in page.url:
                try:
                    logger.log_info("Membuka Homepage Agoda...")
                    safe_goto(page, base_url, timeout=60000, wait_until="commit")
                    time.sleep(3)
                    page.wait_for_timeout(3000)
                    title = page.title()
                    if "Just a moment" in title or "Challenge" in title:
                        logger.log_warning("Terdeteksi Cloudflare Challenge! Menunggu 20 detik ekstra...")
                        page.wait_for_timeout(20000)
                except Exception as e:
                    logger.log_error(f"Gagal akses awal: {e}")
                    continue

            time.sleep(random.randint(3, 4))

            for idx, date_pair in enumerate(dates):
                check_in = date_pair["check_in"]
                check_out = date_pair["check_out"]

                logger.log_info(f"-> Tanggal: {check_in} s/d {check_out}")

                try:
                    is_on_detail_page = False
                    header_el = page.locator(
                        "h1[data-selenium='hotel-header-name'], h3[data-selenium='hotel-name']"
                    ).first
                    if header_el.is_visible():
                        current_page_hotel = header_el.inner_text().strip()
                        if (
                            hotel_name.lower() in current_page_hotel.lower()
                            or current_page_hotel.lower() in hotel_name.lower()
                        ):
                            is_on_detail_page = True

                    if is_on_detail_page:
                        logger.log_info("Posisi: Halaman Detail (Hotel sama). Update Tanggal saja.")

                        page.evaluate("window.scrollTo(0, 0)")
                        time.sleep(1)

                        date_trigger = page.locator("[data-selenium='checkInText']").first
                        if not date_trigger.is_visible():
                            date_trigger = page.locator("div[data-element-name='check-in-box']").first

                        human_click(page, date_trigger)

                    else:
                        logger.log_info("Posisi: Homepage / List. Cari dari awal (Ganti hotel).")

                        # -----------------------------------------------------------
                        # 1. INPUT DESTINATION
                        # -----------------------------------------------------------
                        search_trigger = page.locator("[data-selenium='textInput']")

                        if not search_trigger.is_visible():
                            search_trigger = page.locator("[data-selenium='autocomplete-box']")

                        if not search_trigger.is_visible():
                            logger.log_warning("Search bar tidak ketemu, reload ke Home.")
                            safe_goto(page, task["base_url"])
                            search_trigger = page.locator("[data-selenium='textInput']")

                        human_click(page, search_trigger)

                        time.sleep(1)

                        search_box = page.locator("[data-selenium='textInput']")
                        if not search_box.is_visible():
                            safe_goto(page, base_url, timeout=60000, wait_until="commit")
                            search_box = page.locator("[data-selenium='textInput']")
                            search_box.wait_for(state="visible", timeout=10000)

                        human_type(page, search_box, hotel_name)

                        logger.log_debug(f"Menunggu suggestion: {hotel_name}")
                        page.locator(
                            'div[data-selenium="autocompletePanel"]',
                        ).wait_for(timeout=30000)

                        suggestion = page.locator('li[data-testid="topDestinationListItem"]').first
                        # suggestion.wait_for(timeout=10000)

                        logger.log_debug(f"Suggestion {hotel_name} terdeteksi.")
                        human_click(page, suggestion)
                        logger.log_debug("Suggestion item diklik. Search box terisi.")

                        time.sleep(1)
                        if not page.locator("div.DayPicker-Month").first.is_visible():
                            human_click(page, page.locator("[data-selenium='checkInText']"))

                    # -----------------------------------------------------------
                    # 2. PICK CHECK-IN DATE
                    # -----------------------------------------------------------

                    logger.log_debug("Memilih tanggal Check-In...")
                    time.sleep(1)
                    select_date_with_navigation(page, check_in)
                    time.sleep(0.5)
                    logger.log_debug("Memilih tanggal Check-Out...")
                    select_date_with_navigation(page, check_out)

                    # -----------------------------------------------------------
                    # 3. OCCUPANCY SELECTOR
                    # -----------------------------------------------------------

                    page.locator("[data-selenium='desktop-occ-room-value']").wait_for(timeout=10000)

                    current_rooms = int(page.locator("[data-selenium='desktop-occ-room-value']").inner_text())
                    current_adults = int(page.locator("[data-selenium='desktop-occ-adult-value']").inner_text())
                    logger.log_debug(f"Target kamar: {occupancy_room} | " f"Default di page: {current_rooms}")

                    if occupancy_room > current_rooms:
                        for _ in range(occupancy_room - current_rooms):
                            human_click(
                                page,
                                page.locator(
                                    "button[data-element-name='occupancy-selector-panel-room'][data-selenium='plus']"
                                ),
                            )

                    logger.log_debug(f"Target occupancy: {occupancy_adult} | " f"Default di page: {current_adults}")

                    if occupancy_adult > current_adults:
                        inc = occupancy_adult - current_adults
                        for _ in range(inc):
                            human_click(
                                page,
                                page.locator(
                                    "button[data-element-name='occupancy-selector-panel-adult'][data-selenium='plus']"
                                ),
                            )
                    elif occupancy_adult < current_adults:
                        dec = current_adults - occupancy_adult
                        for _ in range(dec):
                            human_click(
                                page,
                                page.locator(
                                    "button[data-element-name='occupancy-selector-panel-adult'][data-selenium='minus']"
                                ),
                            )

                    current_children = int(page.locator("[data-selenium='desktop-occ-children-value']").inner_text())
                    target_children = len(children_ages)
                    logger.log_debug(f"Target anak: {target_children} | " f"Default di page: {current_children}")

                    if len(children_ages) > 0:
                        for idx, age in enumerate(children_ages):
                            human_click(
                                page,
                                page.locator(
                                    "[data-element-name='occupancy-selector-panel-children'] "
                                    "button[data-selenium='plus']"
                                ),
                            )
                            page.wait_for_timeout(500)

                            age_btn = page.locator(f"(button[data-element-name='occ-child-age-dropdown'])[{idx+1}]")
                            human_click(page, age_btn)

                            age_option = page.locator("li span[data-testid='title']", has_text=str(age))
                            human_click(page, age_option.first)

                    page.locator("[data-selenium='occupancyBox']").click()
                    logger.log_debug("Dropdown occupancy ditutup.")

                    # -----------------------------------------------------------
                    # 4. SEARCH
                    # -----------------------------------------------------------

                    logger.log_info("Mengklik tombol Cari...")
                    search_btn = page.locator("[data-selenium='searchButton']")
                    if not search_btn.is_visible():
                        search_btn = page.locator("[data-element-name='search-button']")
                    human_click(page, search_btn)
                    logger.log_debug('Tombol "Cari" diklik. Menunggu halaman hasil...')

                    time.sleep(3)

                    is_list_page = False if not page.locator("ol.hotel-list-container").first.is_visible() else True

                    # -----------------------------------------------------------
                    # 5. CLICK HOTEL (PAGE 2)
                    # -----------------------------------------------------------

                    if is_list_page or page.locator("[data-selenium='hotel-item']").count() > 0:
                        logger.log_info("Masuk Halaman Daftar Hotel. Memilih hotel...")

                        logger.log_debug("Ambil urutan pertama.")
                        hotel_card = page.locator("h3[data-selenium='hotel-name']").first

                        # Tunggu sampai website selesai load
                        page.wait_for_timeout(3000)

                        hotel_card.scroll_into_view_if_needed()

                        with context.expect_page() as new_tab_info:
                            human_click(page, hotel_card)

                        detail_page = new_tab_info.value
                        detail_page.wait_for_load_state("domcontentloaded")

                        page = detail_page
                        logger.log_info("Pindah ke Tab Detail Hotel.")

                    # -----------------------------------------------------------
                    # 6. SCROLL FULL PAGE (LOAD ROOMS)
                    # -----------------------------------------------------------

                    time.sleep(3)

                    human_scroll(page)

                    try:
                        logger.log_info("Mulai Scraping...")
                        page.wait_for_selector(
                            "div[data-testid='room-item'], div[data-selenium='MasterRoom']", timeout=30000
                        )

                        # -----------------------------------------------------------
                        # 7. SCRAPE ROOMS
                        # -----------------------------------------------------------

                        scraped_data = extract_data(page, hotel_name, check_in, check_out)
                        if scraped_data:
                            hotel_results.append(scraped_data)
                            logger.log_info(f"Berhasil ambil {len(scraped_data['room_options'])} tipe kamar.")
                    except Exception as e:
                        logger.log_error(f"Gagal scraping data kamar, kamar tidak atau sold out: {e}")
                        time.sleep(3)

                except Exception as e:
                    logger.log_error(f"Error pada {check_in}: {e}")
                    page.reload()
                    time.sleep(5)

            all_results[task["key"]] = hotel_results

            if len(context.pages) > 1:
                page.close()
                page = context.pages[0]

        logger.log_info("Menutup Chrome...")
        context.close()

    return all_results


def extract_data(page, hotel_name, check_in, check_out):
    data = {
        "metadata": {
            "hotel_name": hotel_name,
            "check_in": check_in,
            "check_out": check_out,
            "ota": "agoda",
            "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "room_options": [],
    }

    room_cards = page.locator("div[data-testid='room-item']")
    if room_cards.count() == 0:
        room_cards = page.locator("div[data-selenium='MasterRoom']")

    count = room_cards.count()
    for i in range(count):
        room = room_cards.nth(i)
        name = "Unknown"
        name_el = room.locator("[data-testid='room-name']")
        if name_el.count() == 0:
            name_el = room.locator("[data-selenium='masterroom-title-name']")
        name = name_el.inner_text().strip()

        logger.log_debug(f"Ditemukan tipe kamar {name}")

        child_rooms = room.locator("[data-testid='room-offer']")
        if child_rooms.count() == 0:
            child_rooms = room.locator(".ChildRoomsList-room-contents")

        child_count = child_rooms.count()

        logger.log_debug(f"Ditemukan {child_count} jenis tipe kamar.")

        for j in range(child_count):
            child = child_rooms.nth(j)

            benefits = []
            benefit_els = child.locator("button > div > div > span")
            if benefit_els.count() == 0:
                benefit_els = child.locator("div > p[data-testid='text']")

            for k in range(benefit_els.count()):
                txt = benefit_els.nth(k).inner_text().strip()
                if txt:
                    benefits.append(txt)

            logger.log_debug(f"   -> Rate Plan Ditambahkan: {', '.join(benefits)}")

            price = 0
            price_info = child.locator("[data-testid='room-offer-price-info']").first
            if price_info.count() > 0:
                raw = price_info.locator("div[dir='ltr']:not(:has([data-testid='crossout-price']))").first.inner_text()
                price = int("".join(filter(str.isdigit, raw)))

            if price == 0:
                fpc = child.locator("[data-element-name='fpc-room-price']").first
                if fpc.count() > 0:
                    val = fpc.locator("div[dir='ltr']:not(:has([data-testid='crossed-out-price-text']))").first
                    if val:
                        raw_price = val.inner_text()
                        price = int("".join(filter(str.isdigit, raw_price)))

            data["room_options"].append({"room_type": name, "rate_plan": benefits, "price": price})
            logger.log_debug(f"   -> Found: {name} - Rp {price:,}")

    return data
