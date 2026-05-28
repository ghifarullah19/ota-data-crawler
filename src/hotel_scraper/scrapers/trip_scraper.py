import os
import time
import random
from datetime import datetime
from playwright.sync_api import sync_playwright

import hotel_scraper.log.logger as logger
from hotel_scraper.utils.utils import human_click, human_type, human_scroll, safe_goto, apply_stealth

logger = logger.ScraperLogger()


def select_date_trip(page, date_str):
    MONTH_MAP = {
        "01": "Jan",
        "02": "Feb",
        "03": "Mar",
        "04": "Apr",
        "05": "Mei",
        "06": "Jun",
        "07": "Jul",
        "08": "Agu",
        "09": "Sep",
        "10": "Okt",
        "11": "Nov",
        "12": "Des",
    }

    target_date = datetime.strptime(date_str, "%Y-%m-%d")
    year_str = str(target_date.year)
    month_key = f"{target_date.month:02d}"
    day_int = target_date.day

    target_caption = f"{MONTH_MAP[month_key]} {year_str}"
    logger.log_debug(f"Mencari bulan Trip: {target_caption}")

    page.wait_for_selector("//div[contains(@class,'c-calendar')]", timeout=10000)

    for _ in range(12):
        month_locator = page.locator(
            f"//div[@class='c-calendar-month__title' and contains(text(), '{target_caption}')]"
        ).first

        if month_locator.is_visible():
            logger.log_debug(f"Bulan {target_caption} ditemukan.")
            break
        else:
            next_btn = page.locator("//span[@class='c-calendar-icon-next']").first
            if next_btn.is_visible():
                logger.log_debug("Klik Next Month...")
                human_click(page, next_btn)
                time.sleep(random.uniform(0.5, 1.0))
            else:
                logger.log_warning("Tombol Next Month tidak ketemu!")
                break

    day_xpath = (
        f"//div[@class='c-calendar-month__title' and contains(text(), '{target_caption}')]/"
        f"following-sibling::div[@class='c-calendar-month__days']"
        f"//span[@class='day' and text()='{day_int}']/ancestor::li[@role='button']"
    )

    day_btn = page.locator(day_xpath).first
    if day_btn.is_visible():
        day_btn.scroll_into_view_if_needed()
        time.sleep(0.3)

        try:
            logger.log_debug(f"Tanggal {date_str} diklik.")
            human_click(page, day_btn)
        except Exception as e:
            logger.log_error(f"Gagal click tanggal {date_str}: {e}")
            page.evaluate("(element) => element.click()", day_btn.element_handle())

    else:
        logger.log_error(f"Tanggal {date_str} tidak dapat diklik (XPath tidak match).")


def scrape_trip(tasks, headless=False):
    all_results = {}
    user_data_dir = os.path.join(os.getcwd(), "bot_profile/chrome_bot_profile_trip")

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
            viewport={"width": 1380, "height": 768},
            locale="id-ID",
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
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

            base_url = task.get("base_url")

            logger.log_info(f"=== MEMPROSES HOTEL (TRIP): {hotel_name} ===")

            if "trip.com" not in page.url:
                try:
                    logger.log_info("Membuka Homepage Trip...")
                    safe_goto(page, base_url, timeout=60000, wait_until="commit")
                    time.sleep(3)
                except Exception as e:
                    logger.log_error(f"Gagal akses awal: {e}")
                    continue

            time.sleep(random.randint(2, 3))

            for idx, date_pair in enumerate(dates):
                check_in = date_pair["check_in"]
                check_out = date_pair["check_out"]

                logger.log_info(f"-> Tanggal: {check_in} s/d {check_out}")

                try:
                    is_on_detail_page = False
                    header_el = page.locator("h1.headInit_headInit-title_nameA__EE_LB").first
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

                        date_trigger = page.locator("div.destination-inputBox__lJLLb").first
                        if not date_trigger.is_visible():
                            date_trigger = page.locator("div[data-element-name='check-in-box']").first

                        human_click(page, date_trigger)

                    else:
                        logger.log_info("Posisi: Halaman Home/List. Mulai input ulang dari awal.")
                        # -----------------------------------------------------------
                        # 1. INPUT DESTINATION
                        # -----------------------------------------------------------

                        search_box = page.locator("//input[@id='destinationInput']")
                        if not search_box.is_visible():
                            safe_goto(page, base_url)
                            search_box = page.locator("//input[@id='destinationInput']")

                        human_click(page, search_box)
                        human_type(page, search_box, hotel_name)
                        logger.log_debug(f"Input hotel: {hotel_name}")
                        time.sleep(2)
                        page.keyboard.press("Enter")

                        time.sleep(1)
                        check_in_btn = page.locator("//input[@id='checkInInput']")
                        human_click(page, check_in_btn)

                    # -----------------------------------------------------------
                    # 2. PICK DATES
                    # -----------------------------------------------------------

                    time.sleep(1)
                    logger.log_debug("Memilih tanggal Check-In...")
                    select_date_trip(page, check_in)
                    time.sleep(0.5)
                    logger.log_debug("Memilih tanggal Check-Out...")
                    select_date_trip(page, check_out)

                    # -----------------------------------------------------------
                    # 3. OCCUPANCY SELECTOR
                    # -----------------------------------------------------------

                    guest_box = page.locator("//div[@class='JgTLYfe72K8806T3N7YD']")
                    human_click(page, guest_box)
                    logger.log_debug("Menu occupancy dibuka.")

                    current_rooms = 1
                    plus_room_btn = page.locator(
                        "//div[contains(@class,'vXbWptgt_X9bbsuXbUwd')]//i[contains(@class,'plus')]"
                    )

                    while current_rooms < occupancy_room:
                        human_click(page, plus_room_btn)
                        current_rooms += 1
                        time.sleep(0.3)
                    logger.log_debug(f"Rooms set to: {current_rooms}")

                    current_adults = 2
                    plus_adult_btn = page.locator(
                        "//div[contains(@class,'WvxU_nsPGUdzg8kAnPTT')]//i[contains(@class,'plus')]"
                    )
                    minus_adult_btn = page.locator(
                        "//div[contains(@class,'WvxU_nsPGUdzg8kAnPTT')]//i[contains(@class,'minus')]"
                    )

                    if occupancy_adult > current_adults:
                        for _ in range(occupancy_adult - current_adults):
                            human_click(page, plus_adult_btn)
                            time.sleep(0.3)
                    elif occupancy_adult < current_adults:
                        for _ in range(current_adults - occupancy_adult):
                            human_click(page, minus_adult_btn)
                            time.sleep(0.3)
                    logger.log_debug(f"Adults set to: {occupancy_adult}")

                    current_children = 0
                    target_children = len(children_ages)
                    plus_child_btn = page.locator(
                        "//div[contains(@class,'er_yX_llhqRuytVHZkcC')]//i[contains(@class,'plus')]"
                    )

                    while current_children < target_children:
                        human_click(page, plus_child_btn)
                        current_children += 1
                        time.sleep(0.3)

                    done_btn = page.locator("//div[contains(@class,'OVZS4orBSAXrR1ijARZy')]")
                    human_click(page, done_btn)
                    logger.log_debug("Occupancy ditutup.")

                    # -----------------------------------------------------------
                    # 4. SEARCH
                    # -----------------------------------------------------------

                    logger.log_info("Klik tombol Cari...")
                    search_btn = page.locator("//i[contains(@class,'u-icon_search')]")
                    human_click(page, search_btn)
                    logger.log_debug("Tombol Cari diklik.")

                    time.sleep(3)

                    # -----------------------------------------------------------
                    # 5. CLICK HOTEL (PAGE 2) & TAB HANDLING
                    # -----------------------------------------------------------
                    logger.log_info("Masuk halaman list. Mencari hotel...")

                    hotel_link_xpath = "div.hotel-list > div.list-item:first-of-type a.hotelName"
                    hotel_link = page.locator(hotel_link_xpath).first

                    time.sleep(3)

                    if hotel_link.is_visible():
                        hotel_link.scroll_into_view_if_needed()

                        with context.expect_page() as new_tab_info:
                            human_click(page, hotel_link)

                        detail_page = new_tab_info.value
                        detail_page.wait_for_load_state("domcontentloaded")

                        logger.log_info("Pindah ke Tab Detail Hotel.")

                        try:
                            detail_page.wait_for_selector(
                                "//h1[@class='headInit_headInit-title_nameA__EE_LB']", timeout=20000
                            )
                        except Exception as e:
                            logger.log_warning(f"Judul hotel tidak muncul, mungkin layout berbeda. Error: {e}")

                        # -----------------------------------------------------------
                        # 6. SCROLL FULL PAGE (LOAD ROOMS)
                        # -----------------------------------------------------------
                        logger.log_info("Mulai Scrolling untuk load kamar...")
                        human_scroll(detail_page)

                        try:
                            detail_page.wait_for_selector("//div[contains(@class,'commonRoomCard')]", timeout=10000)

                            # -----------------------------------------------------------
                            # 7. SCRAPE ROOMS (EXTRACTION)
                            # -----------------------------------------------------------
                            scraped_data = extract_trip_data(detail_page, hotel_name, check_in, check_out)
                            if scraped_data:
                                hotel_results.append(scraped_data)
                                logger.log_info(f"Berhasil ambil {len(scraped_data['room_options'])} tipe kamar.")

                        except Exception as e:
                            logger.log_warning(
                                f"Card kamar tidak muncul, mungkin tidak ada kamar (sold out). Error: {e}"
                            )

                        detail_page.close()
                        safe_goto(page, base_url)
                        time.sleep(3)
                    else:
                        logger.log_error("Link hotel tidak ditemukan di hasil pencarian.")

                except Exception as e:
                    logger.log_error(f"Error pada {check_in}: {e}")
                    safe_goto(page, base_url)
                    time.sleep(5)

            all_results[task["key"]] = hotel_results

        logger.log_info("Menutup Chrome...")
        context.close()

    return all_results


def extract_trip_data(page, hotel_name, check_in, check_out):
    data = {
        "metadata": {
            "hotel_name": hotel_name,
            "check_in": check_in,
            "check_out": check_out,
            "ota": "trip",
            "scraped_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        },
        "room_options": [],
    }

    room_cards = page.locator("//div[contains(@class,'commonRoomCard')]")
    count = room_cards.count()

    logger.log_debug(f"Ditemukan {count} card room.")

    for i in range(count):
        room = room_cards.nth(i)

        name_el = room.locator("//span[contains(@class,'commonRoomCard-title')]").first
        if name_el.count() > 0:
            room_type_name = name_el.inner_text().strip()
        else:
            room_type_name = "N/A"
            continue

        logger.log_debug(f"Processing Room: {room_type_name}")

        rate_plans_locator = room.locator("//div[contains(@class,'saleRoomItemBox-reservationNotesInfoBox')]")
        rp_count = rate_plans_locator.count()

        for j in range(rp_count):
            rp_el = rate_plans_locator.nth(j)

            benefits_text = rp_el.inner_text().split("\n")

            logger.log_debug(f"  -> Rate Plan Ditambahkan: {benefits_text}")

            price_el = rp_el.locator("xpath=..//div[contains(@class,'saleRoomItemBox-priceBox-displayPrice')]").first

            price = 0
            if price_el.count() > 0:
                price_raw = price_el.inner_text()
                price_clean_str = price_raw.replace(".", "").replace(",", "")
                price_digits_only = "".join(filter(str.isdigit, price_clean_str))
                if price_digits_only:
                    price = int(price_digits_only)

            data["room_options"].append({"room_type": room_type_name, "rate_plan": benefits_text, "price": price})
            logger.log_debug(f"    -> Ditemukan: {room_type_name} - Rp {price:,}")

    return data
