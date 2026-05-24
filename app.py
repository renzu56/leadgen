import os
import threading
import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

import scraper_core as core

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.join(BASE_DIR, "web")
MAX_ACTIVE_JOBS = int(os.getenv("MAX_ACTIVE_JOBS", "1"))

app = FastAPI(title="Lead Scraper Pro", version="1.0.0")

jobs: Dict[str, Dict[str, Any]] = {}
jobs_lock = threading.Lock()


class UrlPayload(BaseModel):
    url: str


class UrlsPayload(BaseModel):
    urls: List[str] = []


class ScrapePayload(BaseModel):
    location: str = ""
    keyword: str = ""
    pages_str: str = "1"
    filter_strength: str = "balanced"
    headless: str = "true"
    platform: str = "instagram"


def now_ms() -> int:
    return int(time.time() * 1000)


def new_job() -> str:
    job_id = uuid.uuid4().hex[:12]
    with jobs_lock:
        active = [j for j in jobs.values() if j.get("status") == "running"]
        if len(active) >= MAX_ACTIVE_JOBS:
            raise HTTPException(status_code=429, detail="Es läuft schon ein Scan. Warte kurz, bis er fertig ist.")
        jobs[job_id] = {
            "id": job_id,
            "status": "running",
            "logs": [],
            "progress": {"current": 0, "total": 0},
            "results": [],
            "error": None,
            "created_at": now_ms(),
            "updated_at": now_ms(),
        }
    return job_id


def update_job(job_id: str, **fields: Any) -> None:
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job.update(fields)
        job["updated_at"] = now_ms()


def job_log(job_id: str, message: str, type_: str = "info") -> None:
    clean_type = type_ if type_ in {"info", "success", "warning", "error"} else "info"
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            return
        job["logs"].append({"message": str(message), "type": clean_type, "ts": now_ms()})
        job["logs"] = job["logs"][-150:]
        job["updated_at"] = now_ms()


def job_progress(job_id: str, current: int, total: int) -> None:
    update_job(job_id, progress={"current": int(current), "total": int(total)})


def browser_options(force_headless: bool):
    options = core.uc.ChromeOptions()
    if force_headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-popup-blocking")
    options.add_argument("--no-first-run")
    options.add_argument("--window-size=1365,900")
    options.add_argument("--remote-debugging-port=9222")
    options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

    chrome_bin = os.getenv("CHROME_BIN") or os.getenv("GOOGLE_CHROME_BIN")
    if chrome_bin:
        options.binary_location = chrome_bin
    return options


def create_render_chrome_driver(options, job_id: str):
    kwargs: Dict[str, Any] = {}
    chrome_bin = os.getenv("CHROME_BIN") or os.getenv("GOOGLE_CHROME_BIN")
    if chrome_bin:
        kwargs["browser_executable_path"] = chrome_bin

    version_main = os.getenv("CHROME_VERSION_MAIN", "").strip()
    if version_main.isdigit():
        kwargs["version_main"] = int(version_main)

    try:
        return core.uc.Chrome(options=options, **kwargs)
    except Exception as first_error:
        job_log(job_id, "Chrome-Start fehlgeschlagen, versuche Fallback ohne feste Version...", "warning")
        kwargs.pop("version_main", None)
        try:
            return core.uc.Chrome(options=options, **kwargs)
        except Exception:
            raise first_error


def accept_google_consent(driver, job_id: str) -> bool:
    consent_selectors = [
        "//button[contains(., 'Alle akzeptieren')]",
        "//button[contains(., 'Accept all')]",
        "//button[contains(., 'Zustimmen')]",
        "//button[@id='L2AGLb']",
    ]
    for selector in consent_selectors:
        try:
            btn = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((By.XPATH, selector)))
            btn.click()
            job_log(job_id, "Consent akzeptiert", "success")
            time.sleep(1)
            return True
        except Exception:
            continue
    job_log(job_id, "Kein Consent-Dialog sichtbar", "info")
    return False


def scrape_worker(job_id: str, payload: ScrapePayload) -> None:
    selected_platform = core.platform_key(payload.platform)
    selected_label = core.platform_label(selected_platform)
    driver = None

    try:
        force_headless = True if not os.getenv("DISPLAY") else str(payload.headless).lower() == "true"
        if force_headless and str(payload.headless).lower() != "true":
            job_log(job_id, "Server-Modus: Browser läuft automatisch unsichtbar/headless", "info")

        job_log(job_id, f"Starte {selected_label}-Lead-Generation...", "info")
        job_log(job_id, "Alte Ergebnisliste wurde zurückgesetzt. Blacklist/Favoriten bleiben gespeichert.", "info")

        options = browser_options(force_headless=force_headless)
        driver = create_render_chrome_driver(options, job_id)
        driver.get("https://www.google.com")
        time.sleep(2)

        accept_google_consent(driver, job_id)

        query = core.build_google_query(selected_platform, payload.location, payload.keyword)
        job_log(job_id, f"Suche: {query}", "info")

        search = WebDriverWait(driver, 12).until(EC.presence_of_element_located((By.NAME, "q")))
        search.clear()
        search.send_keys(query)
        search.send_keys(Keys.RETURN)
        time.sleep(3)

        all_profiles = []
        pages = core.safe_int(payload.pages_str, default=1, minimum=1, maximum=10)

        for page_num in range(1, pages + 1):
            job_progress(job_id, page_num, pages)

            profiles = core.extract_profile_links_from_driver(driver, selected_platform)
            if not profiles:
                profiles = core.extract_profile_links(driver.page_source, selected_platform)

            job_log(job_id, f"Seite {page_num}: {len(profiles)} echte {selected_label}-Kandidaten gefunden", "success")
            all_profiles.extend(profiles)

            if page_num < pages and not core.click_next_google_page(driver):
                job_log(job_id, f"Keine weitere Google-Seite nach Seite {page_num} vorhanden", "warning")
                break
            time.sleep(2)

        try:
            driver.quit()
        finally:
            driver = None

        unique_profiles = core.dedupe_profiles(all_profiles)
        job_log(job_id, f"{len(unique_profiles)} einzigartige Profil-URLs nach De-Dupe", "info")

        filtered = core.lead_filter(
            unique_profiles,
            payload.keyword,
            payload.location,
            payload.filter_strength,
            selected_platform,
        )

        fresh = [lead for lead in filtered if core.normalize_profile_url(lead["url"]) not in core.blacklist]
        removed_done = len(filtered) - len(fresh)
        if removed_done:
            job_log(job_id, f"{removed_done} bereits erledigte/geöffnete Leads aus Blacklist entfernt", "info")

        job_log(job_id, f"Fertig: {len(fresh)} neue Leads werden angezeigt", "success")
        update_job(job_id, status="done", results=fresh)

    except Exception as exc:
        message = str(exc) or exc.__class__.__name__
        job_log(job_id, f"Fehler: {message}", "error")
        update_job(job_id, status="error", error=message, results=[])
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/blacklist")
def get_blacklist():
    return core.get_blacklist()


@app.post("/api/blacklist")
def add_to_blacklist(payload: UrlPayload):
    return core.add_to_blacklist(payload.url)


@app.delete("/api/blacklist")
def remove_from_blacklist(payload: UrlPayload):
    return core.remove_from_blacklist(payload.url)


@app.post("/api/blacklist/reset")
def reset_blacklist():
    return core.reset_blacklist()


@app.get("/api/favorites")
def get_favorites():
    return core.get_favorites()


@app.post("/api/favorites")
def add_to_favorites(payload: UrlPayload):
    return core.add_to_favorites(payload.url)


@app.delete("/api/favorites")
def remove_from_favorites(payload: UrlPayload):
    return core.remove_from_favorites(payload.url)


@app.post("/api/favorites/many")
def add_many_to_favorites(payload: UrlsPayload):
    return core.add_many_to_favorites(payload.urls)


@app.post("/api/start_scraping")
def start_scraping(payload: ScrapePayload):
    job_id = new_job()
    thread = threading.Thread(target=scrape_worker, args=(job_id, payload), daemon=True)
    thread.start()
    return {"ok": True, "job_id": job_id}


@app.get("/api/jobs/{job_id}")
def read_job(job_id: str):
    with jobs_lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job nicht gefunden")
        return dict(job)


@app.get("/eel.js")
def eel_js():
    return FileResponse(os.path.join(WEB_DIR, "eel.js"), media_type="application/javascript")


app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
