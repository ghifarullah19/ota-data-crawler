import os
import json
import argparse
import shutil
import glob
import csv
from datetime import datetime, timedelta

from .scrapers.agoda_scraper import scrape_agoda
from .scrapers.tiket_scraper import scrape_tiket
from .scrapers.trip_scraper import scrape_trip

import hotel_scraper.log.logger as logger

logger = logger.ScraperLogger()


def load_target_hotels(file_path="data/scrape_input/hotels.json"):
    if not os.path.exists(file_path):
        print(f"[ERROR] File tidak ditemukan: {file_path}")
        return {}

    if file_path.endswith(".json"):
        with open(file_path, "r", encoding="utf-8") as f:
            return json.load(f)

    elif file_path.endswith(".csv"):
        hotels = {}
        with open(file_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                key = row.get("key", "")
                hotels[key] = {
                    "hotel_name": row.get("hotel_name", ""),
                    "agoda_url": row.get("agoda_url", ""),
                    "tiket_url": row.get("tiket_url", ""),
                }
        return hotels

    else:
        print(f"[ERROR] Format file tidak didukung: {file_path}")
        return {}


TARGET_HOTELS = load_target_hotels("data/scrape_input/hotels.json")


def clean_chrome_locks(user_data_dir):
    logger.log_info(f"Membersihkan lock files di: {user_data_dir}")

    patterns = [
        os.path.join(user_data_dir, "SingletonLock"),
        os.path.join(user_data_dir, "SingletonCookie"),
        os.path.join(user_data_dir, "SingletonSocket"),
        os.path.join(user_data_dir, "lockfile"),
        os.path.join(user_data_dir, "Default", "Network Action Predictor"),
        os.path.join(user_data_dir, "Default", "Service Worker", "ScriptCache"),
        os.path.join(user_data_dir, "Default", "Service Worker", "ScriptCache", "*"),
        os.path.join(user_data_dir, "Default", "Service Worker", "Database"),
        os.path.join(user_data_dir, "Default", "Service Worker", "Database", "*"),
        os.path.join(user_data_dir, "Default", "Service Worker", "CacheStorage"),
        os.path.join(user_data_dir, "Default", "Service Worker", "CacheStorage", "*"),
    ]

    for pattern in patterns:
        files = glob.glob(pattern)
        for file_path in files:
            if os.path.isdir(file_path):
                shutil.rmtree(file_path, ignore_errors=True)
            else:
                os.remove(file_path)
            logger.log_debug(f"Menghapus lock file: {file_path}")

    logger.log_info("Pembersihan profil selesai. Siap digunakan.")


def parse_arguments():
    parser = argparse.ArgumentParser(description="Hotel Price Scraper")
    parser.add_argument("--ota", choices=["agoda", "tiket", "trip"], help="Jalankan scraper untuk OTA spesifik.")

    parser.add_argument("--start-date", type=str, required=True, help="Tanggal Check-in Awal (format: DD-MM-YYYY).")
    parser.add_argument("--end-date", type=str, required=True, help="Tanggal Check-out Akhir (format: DD-MM-YYYY).")

    parser.add_argument("--occupancy-room", type=int, default=1, help="Jumlah kamar (default: 1).")
    parser.add_argument("--occupancy-adult", type=int, default=1, help="Jumlah orang dewasa (default: 1).")
    parser.add_argument("--children-ages", type=int, nargs="*", default=[], help="Daftar usia anak.")
    parser.add_argument("--headless", type=lambda x: (str(x).lower() == "true"), default=True, help="Headless mode.")

    return parser.parse_args()


def main():
    # -----------------------------------------------------------
    # 0. PARSE ARGUMENTS & VALIDATE INPUT
    # -----------------------------------------------------------

    args = parse_arguments()

    try:
        start_date_obj = datetime.strptime(args.start_date, "%d-%m-%Y")
        end_date_obj = datetime.strptime(args.end_date, "%d-%m-%Y")
    except ValueError:
        logger.log_error("[ERROR] Format tanggal salah! Gunakan format DD-MM-YYYY (contoh: 02-12-2025)")
        return

    if end_date_obj <= start_date_obj:
        logger.log_error("[ERROR] Tanggal Check-out harus LEBIH BESAR dari Check-in!")
        return

    # -----------------------------------------------------------
    # 1. INPUT TASK SCRAPING
    # -----------------------------------------------------------

    tasks = []

    total_nights = (end_date_obj - start_date_obj).days

    date_list = []
    for i in range(total_nights):
        curr_in = start_date_obj + timedelta(days=i)
        curr_out = curr_in + timedelta(days=1)
        date_list.append({"check_in": curr_in.strftime("%Y-%m-%d"), "check_out": curr_out.strftime("%Y-%m-%d")})

    for key, hotel_info in TARGET_HOTELS.items():
        if args.ota == "agoda":
            tasks.append(
                {
                    "hotel_name": hotel_info["hotel_name"],
                    "base_url": hotel_info["agoda_url"],
                    "dates": date_list,
                    "config": {
                        "rooms": args.occupancy_room,
                        "adults": args.occupancy_adult,
                        "children": args.children_ages,
                    },
                    "key": key,
                }
            )
        elif args.ota == "tiket":
            tasks.append(
                {
                    "hotel_name": hotel_info["hotel_name"],
                    "base_url": hotel_info["tiket_url"],
                    "dates": date_list,
                    "config": {
                        "rooms": args.occupancy_room,
                        "adults": args.occupancy_adult,
                        "children": args.children_ages,
                    },
                    "key": key,
                }
            )
        elif args.ota == "trip":
            tasks.append(
                {
                    "hotel_name": hotel_info["hotel_name"],
                    "base_url": hotel_info["trip_url"],
                    "dates": date_list,
                    "config": {
                        "rooms": args.occupancy_room,
                        "adults": args.occupancy_adult,
                        "children": args.children_ages,
                    },
                    "key": key,
                }
            )

    # -----------------------------------------------------------
    # 2. RUN SCRAPER SESSION
    # -----------------------------------------------------------

    logger.log_info(f"=== MEMULAI SESI SCRAPING: {len(tasks)} Hotel, {total_nights} Malam ===")

    if args.ota == "agoda":
        USER_DATA_DIR = os.path.join(os.getcwd(), "bot_profile/chrome_bot_profile_agoda")
        clean_chrome_locks(USER_DATA_DIR)
        results = scrape_agoda(tasks, headless=args.headless)
    elif args.ota == "tiket":
        results = scrape_tiket(tasks, headless=args.headless)
    elif args.ota == "trip":
        USER_DATA_DIR = os.path.join(os.getcwd(), "bot_profile/chrome_bot_profile_trip")
        clean_chrome_locks(USER_DATA_DIR)
        results = scrape_trip(tasks, headless=args.headless)

    # -----------------------------------------------------------
    # 3. SIMPAN HASIL SCRAPING
    # -----------------------------------------------------------

    str_start = start_date_obj.strftime("%d%m%Y")
    str_end = end_date_obj.strftime("%d%m%Y")

    for hotel_key, data_list in results.items():
        if not data_list:
            continue

        output_file = f"data/scrape_result/{args.ota}/{args.ota}_{hotel_key}_{str_start}_{str_end}.json"
        os.makedirs(f"data/scrape_result/{args.ota}", exist_ok=True)

        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(data_list, f, indent=4, ensure_ascii=False)

        logger.log_info(f"Data tersimpan: {output_file} ({len(data_list)} item)")

    logger.log_info("=== PROSES SELESAI ===")


if __name__ == "__main__":
    main()
