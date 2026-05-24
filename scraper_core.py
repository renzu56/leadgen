import eel
import threading
import time
import re
import json
import os
import sys
from html import unescape
from urllib.parse import urlparse, parse_qs, unquote, quote

import undetected_chromedriver as uc
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# ------------------------------------------------------------
# Pfade: funktioniert lokal UND später als PyInstaller-EXE
# ------------------------------------------------------------
APP_DIR = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
BUNDLE_DIR = getattr(sys, "_MEIPASS", APP_DIR)
WEB_DIR = os.path.join(BUNDLE_DIR, "web") if os.path.exists(os.path.join(BUNDLE_DIR, "web")) else BUNDLE_DIR

eel.init(WEB_DIR)

BLACKLIST_FILE = os.path.join(APP_DIR, "blacklist.json")   # erledigte / bereits geöffnete Leads
FAVORITES_FILE = os.path.join(APP_DIR, "favorites.json")   # gespeicherte Favoriten

# ------------------------------------------------------------
# Plattformen
# ------------------------------------------------------------
PLATFORMS = {
    "instagram": {
        "label": "Instagram",
        "domains": ["instagram.com"],
        "query_parts": [
            "site:instagram.com",
            "-inurl:/p/", "-inurl:/reel/", "-inurl:/reels/", "-inurl:/tv/",
            "-inurl:/stories/", "-inurl:/explore/", "-inurl:/tags/", "-inurl:/accounts/",
        ],
    },
    "linkedin": {
        "label": "LinkedIn Profile",
        "domains": ["linkedin.com"],
        "query_parts": [
            "(site:linkedin.com/in OR site:linkedin.com/company)",
            "-inurl:/posts/", "-inurl:/pulse/", "-inurl:/learning/", "-inurl:/feed/",
            "-inurl:/jobs/", "-inurl:/school/", "-inurl:/showcase/", "-inurl:/groups/",
            "-inurl:/recent-activity/", "-inurl:/details/",
        ],
    },
    "facebook": {
        "label": "Facebook",
        "domains": ["facebook.com"],
        "query_parts": [
            "site:facebook.com",
            "-inurl:/posts/", "-inurl:/photos/", "-inurl:/videos/", "-inurl:/reel/",
            "-inurl:/watch/", "-inurl:/groups/", "-inurl:/events/", "-inurl:/marketplace/",
        ],
    },
    "tiktok": {
        "label": "TikTok",
        "domains": ["tiktok.com"],
        "query_parts": ["site:tiktok.com/@", "-inurl:/video/", "-inurl:/music/", "-inurl:/tag/"],
    },
    "youtube": {
        "label": "YouTube",
        "domains": ["youtube.com"],
        "query_parts": ["(site:youtube.com/@ OR site:youtube.com/channel OR site:youtube.com/c)", "-inurl:/watch", "-inurl:/shorts/", "-inurl:/playlist"],
    },
    "x": {
        "label": "X / Twitter",
        "domains": ["x.com", "twitter.com"],
        "query_parts": ["(site:x.com OR site:twitter.com)", "-inurl:/status/", "-inurl:/search", "-inurl:/hashtag/", "-inurl:/i/"],
    },
    "pinterest": {
        "label": "Pinterest",
        "domains": ["pinterest.com"],
        "query_parts": ["site:pinterest.com", "-inurl:/pin/", "-inurl:/search/", "-inurl:/ideas/"],
    },
    "xing": {
        "label": "Xing",
        "domains": ["xing.com"],
        "query_parts": ["site:xing.com/profile", "-inurl:/jobs/", "-inurl:/events/", "-inurl:/companies/"],
    },
}

INVALID_PATHS = {
    "instagram": {
        "about", "accounts", "api", "blog", "business", "challenge", "developer", "direct",
        "directory", "emails", "explore", "graphql", "help", "legal", "login", "oauth",
        "p", "privacy", "push", "reel", "reels", "stories", "tags", "terms", "tv", "web",
    },
    "linkedin": {
        "advice", "authwall", "checkpoint", "company-beta", "directory", "feed", "help", "jobs",
        "learning", "login", "mynetwork", "notifications", "posts", "pulse", "sales", "search",
    },
    "facebook": {
        "about", "ads", "business", "events", "friends", "gaming", "groups", "help", "home", "login",
        "marketplace", "messages", "pages", "photos", "plugins", "policies", "posts", "privacy", "profile.php",
        "reel", "reels", "search", "settings", "share", "stories", "watch",
    },
    "tiktok": {"about", "business", "discover", "explore", "foryou", "login", "music", "search", "tag", "video"},
    "youtube": {"about", "account", "feed", "playlist", "results", "shorts", "watch"},
    "x": {"compose", "explore", "hashtag", "home", "i", "intent", "login", "messages", "notifications", "search", "settings", "share"},
    "pinterest": {"about", "business", "categories", "ideas", "login", "pin", "search", "settings", "today"},
    "xing": {"communities", "companies", "events", "jobs", "login", "news", "pages", "profile"},
}

BAD_CONTEXT_HINTS = [
    "not found", "seite nicht gefunden", "page isn't available", "sorry, this page", "404",
    "sign in", "log in to", "anmelden", "login",
]


# ------------------------------------------------------------
# JSON Speicher
# ------------------------------------------------------------
def load_json_set(path):
    if not os.path.exists(path):
        return set()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, list):
            return set()
        normalized = set()
        for item in data:
            url = normalize_profile_url(item)
            if url:
                normalized.add(url)
        return normalized
    except Exception:
        return set()


def save_json_set(path, values):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(values), f, ensure_ascii=False, indent=2)


# ------------------------------------------------------------
# URL- / Profil-Normalisierung
# ------------------------------------------------------------
def platform_key(value):
    key = str(value or "instagram").strip().lower()
    return key if key in PLATFORMS else "instagram"


def platform_label(key):
    return PLATFORMS[platform_key(key)]["label"]


def clean_google_redirect(raw_url):
    """Extrahiert echte Ziel-URL aus Google-Redirects wie /url?q=..."""
    if not raw_url:
        return ""
    raw_url = unquote(unescape(str(raw_url))).strip()

    if raw_url.startswith("//"):
        raw_url = "https:" + raw_url

    parsed = urlparse(raw_url)
    if "google." in parsed.netloc and parsed.path.startswith("/url"):
        q = parse_qs(parsed.query).get("q", [""])[0]
        if q:
            raw_url = unquote(unescape(q)).strip()
            parsed = urlparse(raw_url)

    # LinkedIn/Facebook liefern in Google manchmal Redirect- oder Authwall-Links.
    # Die echte Profil-/Company-URL steckt dann in sessionRedirect/u.
    host = parsed.netloc.lower()
    query = parse_qs(parsed.query)
    if host_matches(host, ["linkedin.com"]) and parsed.path.lower().startswith("/authwall"):
        target = query.get("sessionRedirect", [""])[0]
        if target:
            target = unquote(unescape(target)).strip()
            if target.startswith("/"):
                target = "https://www.linkedin.com" + target
            return target

    if host_matches(host, ["facebook.com"]) and parsed.path.lower().startswith("/l.php"):
        target = query.get("u", [""])[0]
        if target:
            target = unquote(unescape(target)).strip()
            if target.startswith("/"):
                target = "https://www.facebook.com" + target
            return target

    return raw_url


def host_matches(host, domains):
    host = (host or "").lower().lstrip("www.").lstrip("m.").lstrip("de.").lstrip("en.")
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def detect_platform(raw_url):
    raw_url = clean_google_redirect(raw_url)
    parsed = urlparse(raw_url if re.match(r"^[a-z]+://", raw_url, re.I) else "https://" + raw_url.lstrip("/"))
    host = parsed.netloc.lower()
    for key, config in PLATFORMS.items():
        if host_matches(host, config["domains"]):
            return key
    return None


def safe_segment(segment):
    segment = unquote(str(segment or "")).strip().strip("/")
    segment = segment.split("?")[0].split("#")[0]
    return segment


def slug_ok(slug, pattern=r"[A-Za-z0-9_.-]{2,100}", allow_numeric=True):
    if not slug:
        return False
    slug = safe_segment(slug)
    if not re.fullmatch(pattern, slug):
        return False
    if not allow_numeric and re.fullmatch(r"\d+", slug):
        return False
    if slug.startswith((".", "-", "_")) or slug.endswith((".", "-", "_")):
        return False
    if ".." in slug:
        return False
    return True


def parse_social_profile(raw_url, preferred_platform=None):
    """Erkennt Profil-/Account-URLs pro Plattform und gibt ein einheitliches Objekt zurück."""
    raw_url = clean_google_redirect(raw_url)
    if not raw_url:
        return None

    # Fallback: alter Instagram-Username ohne URL.
    if preferred_platform in (None, "instagram") and re.fullmatch(r"[A-Za-z0-9_.]{3,30}", raw_url):
        if slug_ok(raw_url, r"[A-Za-z0-9_.]{3,30}", allow_numeric=False) and raw_url.lower() not in INVALID_PATHS["instagram"]:
            username = raw_url.lower()
            return {
                "platform": "instagram",
                "url": f"https://www.instagram.com/{username}/",
                "username": username,
                "profile_name": f"@{username}",
            }

    if not re.match(r"^[a-z]+://", raw_url, re.I):
        raw_url = "https://" + raw_url.lstrip("/")

    parsed = urlparse(raw_url)
    key = platform_key(preferred_platform or detect_platform(raw_url) or "instagram")
    config = PLATFORMS[key]
    if not host_matches(parsed.netloc, config["domains"]):
        return None

    path = parsed.path or "/"
    segments = [safe_segment(s) for s in path.split("/") if safe_segment(s)]
    first = segments[0].lower() if segments else ""

    if key == "instagram":
        if not segments:
            return None
        username = segments[0]
        if not slug_ok(username, r"[A-Za-z0-9_.]{3,30}", allow_numeric=False):
            return None
        if username.lower() in INVALID_PATHS[key]:
            return None
        username = username.lower()
        return {
            "platform": key,
            "url": f"https://www.instagram.com/{username}/",
            "username": username,
            "profile_name": f"@{username}",
        }

    if key == "linkedin":
        if len(segments) < 2 or first not in {"in", "company"}:
            return None
        slug = segments[1].lower()
        if not slug_ok(slug, r"[A-Za-z0-9_.%-]{2,100}"):
            return None
        return {
            "platform": key,
            "url": f"https://www.linkedin.com/{first}/{quote(slug, safe='._-%')}/",
            "username": slug,
            "profile_name": f"{first}/{slug}",
        }

    if key == "facebook":
        if parsed.path.lower().startswith("/profile.php"):
            fb_id = parse_qs(parsed.query).get("id", [""])[0]
            if not re.fullmatch(r"\d{5,}", fb_id):
                return None
            return {
                "platform": key,
                "url": f"https://www.facebook.com/profile.php?id={fb_id}",
                "username": fb_id,
                "profile_name": f"profile:{fb_id}",
            }
        if not segments or first in INVALID_PATHS[key]:
            return None
        slug = segments[0]
        if not slug_ok(slug, r"[A-Za-z0-9.]{3,80}"):
            return None
        slug = slug.lower()
        return {
            "platform": key,
            "url": f"https://www.facebook.com/{slug}/",
            "username": slug,
            "profile_name": slug,
        }

    if key == "tiktok":
        if not segments or not segments[0].startswith("@"):
            return None
        username = segments[0][1:].lower()
        if not slug_ok(username, r"[A-Za-z0-9_.]{2,30}", allow_numeric=False):
            return None
        if username in INVALID_PATHS[key]:
            return None
        return {
            "platform": key,
            "url": f"https://www.tiktok.com/@{username}/",
            "username": username,
            "profile_name": f"@{username}",
        }

    if key == "youtube":
        if not segments:
            return None
        first_raw = segments[0]
        first_low = first_raw.lower()
        if first_low.startswith("@"):
            handle = first_raw[1:].lower()
            if not slug_ok(handle, r"[A-Za-z0-9_.-]{3,30}", allow_numeric=False):
                return None
            return {
                "platform": key,
                "url": f"https://www.youtube.com/@{handle}/",
                "username": handle,
                "profile_name": f"@{handle}",
            }
        if first_low in {"channel", "c", "user"} and len(segments) >= 2:
            slug = segments[1]
            if not slug_ok(slug, r"[A-Za-z0-9_.-]{2,120}"):
                return None
            return {
                "platform": key,
                "url": f"https://www.youtube.com/{first_low}/{quote(slug, safe='._-')}/",
                "username": slug,
                "profile_name": f"{first_low}/{slug}",
            }
        return None

    if key == "x":
        if not segments or first in INVALID_PATHS[key]:
            return None
        handle = segments[0].lower()
        if not slug_ok(handle, r"[A-Za-z0-9_]{3,15}", allow_numeric=False):
            return None
        return {
            "platform": key,
            "url": f"https://x.com/{handle}/",
            "username": handle,
            "profile_name": f"@{handle}",
        }

    if key == "pinterest":
        if not segments or first in INVALID_PATHS[key]:
            return None
        slug = segments[0].lower()
        if not slug_ok(slug, r"[A-Za-z0-9_.-]{3,80}", allow_numeric=False):
            return None
        return {
            "platform": key,
            "url": f"https://www.pinterest.com/{slug}/",
            "username": slug,
            "profile_name": slug,
        }

    if key == "xing":
        if len(segments) < 2 or first != "profile":
            return None
        slug = segments[1]
        if not slug_ok(slug, r"[A-Za-z0-9_.-]{3,100}", allow_numeric=False):
            return None
        return {
            "platform": key,
            "url": f"https://www.xing.com/profile/{quote(slug, safe='._-')}",
            "username": slug,
            "profile_name": slug.replace("_", " "),
        }

    return None


def normalize_profile_url(raw_url_or_username, preferred_platform=None):
    profile = parse_social_profile(raw_url_or_username, preferred_platform)
    return profile["url"] if profile else None


# Wird beim Start geladen und danach immer normalisiert gespeichert.
blacklist = load_json_set(BLACKLIST_FILE)
favorites = load_json_set(FAVORITES_FILE)


# ------------------------------------------------------------
# Eel API: Blacklist / Favoriten
# ------------------------------------------------------------
@eel.expose
def get_blacklist():
    return sorted(blacklist)


@eel.expose
def add_to_blacklist(url):
    normalized = normalize_profile_url(url)
    if not normalized:
        return False
    blacklist.add(normalized)
    save_json_set(BLACKLIST_FILE, blacklist)
    return True


@eel.expose
def remove_from_blacklist(url):
    normalized = normalize_profile_url(url)
    if not normalized:
        return False
    blacklist.discard(normalized)
    save_json_set(BLACKLIST_FILE, blacklist)
    return True


@eel.expose
def reset_blacklist():
    removed = len(blacklist)
    blacklist.clear()
    save_json_set(BLACKLIST_FILE, blacklist)
    return {"ok": True, "removed": removed}


@eel.expose
def get_favorites():
    return sorted(favorites)


@eel.expose
def add_to_favorites(url):
    normalized = normalize_profile_url(url)
    if not normalized:
        return False
    favorites.add(normalized)
    save_json_set(FAVORITES_FILE, favorites)
    return True


@eel.expose
def remove_from_favorites(url):
    normalized = normalize_profile_url(url)
    if not normalized:
        return False
    favorites.discard(normalized)
    save_json_set(FAVORITES_FILE, favorites)
    return True


@eel.expose
def add_many_to_favorites(urls):
    added = 0
    for url in urls or []:
        normalized = normalize_profile_url(url)
        if normalized and normalized not in favorites:
            favorites.add(normalized)
            added += 1
    save_json_set(FAVORITES_FILE, favorites)
    return {"ok": True, "added": added, "total": len(favorites)}


# ------------------------------------------------------------
# Lead Generation
# ------------------------------------------------------------
@eel.expose
def start_scraping(location, keyword, pages_str, filter_strength, headless, platform="instagram"):
    """Wird vom Frontend aufgerufen. Führt die komplette Automatisierung durch."""
    selected_platform = platform_key(platform)
    selected_label = platform_label(selected_platform)

    def worker():
        driver = None
        try:
            eel.add_log(f"🚀 Starte {selected_label}-Lead-Generation...", "info")
            eel.add_log("🧹 Alte Ergebnisliste wurde zurückgesetzt. Blacklist/Favoriten bleiben gespeichert.", "info")

            options = uc.ChromeOptions()
            if headless == "true":
                options.add_argument("--headless=new")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_argument("--disable-popup-blocking")
            options.add_argument("--no-first-run")
            options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

            driver = create_chrome_driver(options)
            driver.get("https://www.google.com")
            time.sleep(2)

            accept_google_consent(driver)

            query = build_google_query(selected_platform, location, keyword)
            eel.add_log(f"🔍 Suche: {query}", "info")

            search = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.NAME, "q")))
            search.clear()
            search.send_keys(query)
            search.send_keys(Keys.RETURN)
            time.sleep(3)

            all_profiles = []
            pages = safe_int(pages_str, default=1, minimum=1, maximum=20)

            for page_num in range(1, pages + 1):
                eel.update_progress(page_num, pages)

                profiles = extract_profile_links_from_driver(driver, selected_platform)
                if not profiles:
                    profiles = extract_profile_links(driver.page_source, selected_platform)

                eel.add_log(f"Seite {page_num}: {len(profiles)} echte {selected_label}-Kandidaten gefunden", "success")
                all_profiles.extend(profiles)

                if page_num < pages and not click_next_google_page(driver):
                    eel.add_log(f"Keine weitere Google-Seite nach Seite {page_num} vorhanden", "warning")
                    break
                time.sleep(2)

            driver.quit()
            driver = None

            unique_profiles = dedupe_profiles(all_profiles)
            eel.add_log(f"📊 {len(unique_profiles)} einzigartige Profil-URLs nach De-Dupe", "info")

            filtered = lead_filter(unique_profiles, keyword, location, filter_strength, selected_platform)

            # Schon geöffnete / erledigte Leads werden bei neuer Generation direkt rausgenommen.
            fresh = [lead for lead in filtered if normalize_profile_url(lead["url"]) not in blacklist]
            removed_done = len(filtered) - len(fresh)
            if removed_done:
                eel.add_log(f"🚫 {removed_done} bereits erledigte/geöffnete Leads aus Blacklist entfernt", "info")

            eel.add_log(f"✅ Fertig: {len(fresh)} neue Leads werden angezeigt", "success")
            eel.display_results(fresh)

        except Exception as e:
            eel.add_log(f"❌ Fehler: {str(e)}", "error")
        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass

    threading.Thread(target=worker, daemon=True).start()


def create_chrome_driver(options):
    """Startet Chrome robust: zuerst mit deiner bisherigen Version, dann Fallback automatisch."""
    try:
        return uc.Chrome(options=options, version_main=146)
    except Exception as first_error:
        eel.add_log("⚠️ Chrome-Version 146 passte nicht, versuche automatische Erkennung...", "warning")
        try:
            return uc.Chrome(options=options)
        except Exception:
            raise first_error


def safe_int(value, default=1, minimum=1, maximum=20):
    try:
        number = int(value)
    except Exception:
        number = default
    return max(minimum, min(maximum, number))


def accept_google_consent(driver):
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
            eel.add_log("🍪 Consent-Dialog akzeptiert", "success")
            time.sleep(1)
            return True
        except Exception:
            continue
    eel.add_log("ℹ️ Kein Consent-Dialog sichtbar", "info")
    return False


def build_google_query(platform, location, keyword):
    key = platform_key(platform)
    parts = list(PLATFORMS[key]["query_parts"])
    keyword = (keyword or "").strip()
    location = (location or "").strip()
    if keyword:
        parts.append(f'"{keyword}"')
    if location:
        parts.append(f'"{location}"')
    return " ".join(parts)


def click_next_google_page(driver):
    selectors = [
        (By.CSS_SELECTOR, "a#pnnext"),
        (By.XPATH, "//a[@aria-label='Next page']"),
        (By.XPATH, "//a[contains(., 'Weiter') or contains(., 'Next')]"),
    ]
    for by, selector in selectors:
        try:
            next_btn = WebDriverWait(driver, 3).until(EC.element_to_be_clickable((by, selector)))
            next_btn.click()
            return True
        except Exception:
            continue
    return False


def google_context_relevant(context, platform):
    """Hält Google-Navigation, People-Directories und ähnliche Fake-Treffer aus der Lead-Liste raus."""
    key = platform_key(platform)
    text = re.sub(r"\s+", " ", (context or "")).strip().lower()
    if len(text) < 8:
        return False

    generic_noise = [
        "people also ask", "ähnliche fragen", "weitere ergebnisse", "more results",
        "related searches", "verwandte suchanfragen", "bilder", "videos", "maps",
        "google", "cache",
    ]
    # Nicht jedes Vorkommen von Google killen, aber reine Google-UI-Blöcke schon.
    if any(phrase in text for phrase in generic_noise[:7]):
        return False

    if key == "linkedin":
        linkedin_noise = [
            "profiles of professionals named", "professionals named", "personen namens",
            "people named", "linkedin members", "directory", "jobs on linkedin",
            "linkedin learning", "influencer", "followers on linkedin",
        ]
        if any(phrase in text for phrase in linkedin_noise):
            return False

    return True


def candidate_result_blocks(driver):
    """Liest echte Google-Suchergebnis-Blöcke statt alle versteckten Links im HTML."""
    blocks = []
    seen = set()
    selectors = [
        "div.MjjYud",
        "div.g",
        "div[data-sokoban-container]",
    ]
    for selector in selectors:
        try:
            for block in driver.find_elements(By.CSS_SELECTOR, selector):
                try:
                    key = block.id
                except Exception:
                    key = str(id(block))
                if key not in seen:
                    seen.add(key)
                    blocks.append(block)
        except Exception:
            continue
    return blocks


def anchor_title_text(anchor):
    """Nimmt bevorzugt den sichtbaren Google-Titel statt versteckte Sitelinks."""
    try:
        headings = anchor.find_elements(By.CSS_SELECTOR, "h3")
        for heading in headings:
            text = re.sub(r"\s+", " ", heading.text or "").strip()
            if text:
                return text
    except Exception:
        pass
    try:
        return re.sub(r"\s+", " ", anchor.text or "").strip()
    except Exception:
        return ""


def extract_profile_links_from_driver(driver, platform):
    """Extrahiert nur echte Profil-URLs aus sichtbaren Google-Ergebnisblöcken."""
    key = platform_key(platform)
    profiles = []
    seen = set()

    link_selector = ",".join([f"a[href*='{domain}']" for domain in PLATFORMS[key]["domains"]])

    # 1) Primär echte Google-Result-Cards auslesen.
    # Bei LinkedIn nehmen wir pro Card nur den Haupttitel-Link, nicht Sitelinks/ähnliche Profile.
    for block in candidate_result_blocks(driver):
        try:
            block_text = re.sub(r"\s+", " ", block.text or "").strip()
            if not google_context_relevant(block_text, key):
                continue

            anchors = block.find_elements(By.CSS_SELECTOR, link_selector)
            candidate_links = []
            for anchor in anchors:
                href = anchor.get_attribute("href") or ""
                title = anchor_title_text(anchor)
                if key == "linkedin" and not title:
                    continue
                # Der echte Google-Haupttreffer hat fast immer einen h3-Titel.
                # Damit vermeiden wir versteckte/ähnliche LinkedIn-Links aus derselben Card.
                if key == "linkedin":
                    try:
                        if not anchor.find_elements(By.CSS_SELECTOR, "h3"):
                            continue
                    except Exception:
                        continue
                candidate_links.append((href, f"{title} {block_text}".strip()))

            if key == "linkedin" and candidate_links:
                candidate_links = candidate_links[:1]

            for href, context in candidate_links:
                profile = make_profile(href, context, key)
                if profile and profile["url"] not in seen:
                    seen.add(profile["url"])
                    profiles.append(profile)
        except Exception:
            continue

    # 2) Fallback: einzelne sichtbare Links, aber nur mit brauchbarem Text-Kontext.
    # Für LinkedIn ist der HTML-Fallback absichtlich aus, weil er oft versteckte Fake-/Directory-Links findet.
    if not profiles and key != "linkedin":
        try:
            anchors = driver.find_elements(By.CSS_SELECTOR, link_selector)
        except Exception:
            anchors = []

        for anchor in anchors:
            try:
                href = anchor.get_attribute("href") or ""
                text = anchor_title_text(anchor)
                if not google_context_relevant(text, key):
                    continue
                profile = make_profile(href, text, key)
                if profile and profile["url"] not in seen:
                    seen.add(profile["url"])
                    profiles.append(profile)
            except Exception:
                continue

    return profiles


def extract_profile_links(html, platform):
    """Fallback: URLs aus HTML/Text extrahieren; keine beliebigen @handles mehr."""
    key = platform_key(platform)
    if key == "linkedin":
        return []

    profiles = []
    seen = set()
    html = unescape(html or "")

    domain_regex = "|".join(re.escape(domain) for domain in PLATFORMS[key]["domains"])
    pattern = rf"(?:https?:)?//(?:[A-Za-z0-9.-]+\.)?(?:{domain_regex})/[^\s\"'<>]+"
    for match in re.finditer(pattern, html, re.IGNORECASE):
        raw_url = match.group(0)
        start = max(0, match.start() - 250)
        end = min(len(html), match.end() + 250)
        context = re.sub(r"\s+", " ", html[start:end]).strip()
        profile = make_profile(raw_url, context, key)
        if profile and profile["url"] not in seen:
            seen.add(profile["url"])
            profiles.append(profile)

    return profiles


def make_profile(raw_url, context="", platform="instagram"):
    key = platform_key(platform)
    profile = parse_social_profile(raw_url, key)
    if not profile:
        return None

    context = re.sub(r"\s+", " ", (context or "")).strip()
    context_lower = context.lower()
    raw_lower = clean_google_redirect(raw_url).lower()

    blocked_path_parts = {
        "instagram": ["/p/", "/reel/", "/reels/", "/tv/", "/stories/", "/explore/", "/tags/"],
        "linkedin": [
            "/jobs/", "/posts/", "/pulse/", "/learning/", "/feed/",
            "/school/", "/showcase/", "/groups/", "/recent-activity/", "/details/",
        ],
        "facebook": ["/posts/", "/photos/", "/videos/", "/reel/", "/watch/", "/groups/", "/events/"],
        "tiktok": ["/video/", "/music/", "/tag/"],
        "youtube": ["/watch", "/shorts/", "/playlist"],
        "x": ["/status/", "/hashtag/", "/search", "/i/"],
        "pinterest": ["/pin/", "/search/", "/ideas/"],
        "xing": ["/jobs/", "/events/", "/companies/"],
    }

    if any(path in raw_lower for path in blocked_path_parts.get(key, [])):
        return None
    if key == "linkedin" and not is_legit_linkedin_profile(profile, context, raw_url):
        return None
    if any(hint in context_lower for hint in BAD_CONTEXT_HINTS) and len(context_lower) < 180:
        return None

    profile["context"] = context[:1400]
    profile["platform_label"] = platform_label(key)
    return profile


def is_legit_linkedin_profile(profile, context="", raw_url=""):
    """LinkedIn: Profile + Firmen behalten, aber Posts/Directory/Auth-Noise rauswerfen."""
    name = (profile.get("profile_name") or "").lower()
    slug = (profile.get("username") or "").lower()
    ctx = re.sub(r"\s+", " ", (context or "")).lower()
    raw = clean_google_redirect(raw_url).lower()

    if not (name.startswith("in/") or name.startswith("company/")):
        return False

    # Google/LinkedIn Directory-Seiten sind keine einzelnen Leads.
    hard_noise = [
        "profiles of professionals named", "professionals named", "personen namens",
        "people named", "linkedin members", "linkedin member directory",
        "public profile directory", "linkedin directory", "jobs on linkedin",
        "linkedin learning", "recent activity", "view all posts",
    ]
    if any(phrase in ctx for phrase in hard_noise):
        return False

    # Slugs, die sichtbar keine Profil-/Company-Slugs sind.
    bad_slugs = {
        "feed", "jobs", "posts", "pulse", "learning", "school", "showcase",
        "groups", "company", "in", "pub", "directory", "search", "login",
        "authwall", "checkpoint", "recent-activity", "details",
    }
    if not slug or slug in bad_slugs:
        return False

    if name.startswith("in/"):
        # Personenprofile: echte Namen/Handles sind fast nie nur Zahlen oder ultrakurz.
        if len(slug) < 5 or re.fullmatch(r"\d+", slug):
            return False
        if slug.count("-") == 0 and len(slug) < 7:
            return False

    return True


def dedupe_profiles(profiles):
    unique = {}
    for profile in profiles:
        parsed = parse_social_profile(profile.get("url"), profile.get("platform"))
        if not parsed:
            continue
        url = parsed["url"]
        if url not in unique:
            profile.update(parsed)
            unique[url] = profile
        else:
            old_context = unique[url].get("context", "")
            new_context = profile.get("context", "")
            if new_context and new_context not in old_context:
                unique[url]["context"] = (old_context + " " + new_context)[:1800]
    return list(unique.values())


# ------------------------------------------------------------
# Filter / Scoring
# ------------------------------------------------------------
def lead_filter(profiles, keyword, location, strength, platform):
    key = platform_key(platform)
    if key == "instagram":
        return instagram_filter(profiles, keyword, location, strength)
    return general_profile_filter(profiles, keyword, location, strength, key)


def instagram_filter(profiles, keyword, location, strength):
    """Instagram bekommt das bekannte Social-/Influencer-/Business-Rating."""
    kw = (keyword or "").strip().lower()
    loc = (location or "").strip().lower()

    business_terms = [
        "business", "shop", "store", "official", "company", "studio", "salon", "clinic",
        "fitness", "gym", "restaurant", "cafe", "café", "hotel", "agency", "consulting",
        "pro", "center", "centre", "gmbh", "group", "club", "praxis", "team", "booking",
        "kontakt", "termin", "öffnungszeiten", "adresse", "dienstleistung", "service",
        "creator", "influencer", "coach", "artist", "model", "blogger",
    ]
    negative_terms = [
        "fanpage", "fan page", "fan", "memes", "meme", "quote", "quotes", "daily", "private",
        "privat", "personal", "family", "familie", "backup", "spam", "giveaway", "parody",
        "not found", "page isn't available", "seite nicht gefunden",
    ]

    thresholds = {
        "strict": (70, 48),
        "balanced": (55, 32),
        "loose": (40, 22),
    }
    high_threshold, medium_threshold = thresholds.get(strength, thresholds["balanced"])

    results = []
    for profile in profiles:
        parsed = parse_social_profile(profile.get("url"), "instagram")
        if not parsed:
            continue

        username = parsed["username"].lower()
        context = (profile.get("context") or "").lower()
        text = f"{username} {context}"

        score = 0
        reasons = []

        if "instagram" in text:
            score += 10

        biz_hits = [term for term in business_terms if term in text]
        if biz_hits:
            score += min(len(biz_hits) * 8, 34)
            reasons.append("Instagram-Signal")

        if kw:
            keyword_parts = [part for part in re.split(r"\s+", kw) if len(part) >= 3]
            if kw in text:
                score += 30
                reasons.append(f"Keyword: {kw}")
            elif any(part in text for part in keyword_parts):
                score += 15
                reasons.append("Keyword ähnlich")
            else:
                score -= 12

        if loc:
            if loc in text:
                score += 24
                reasons.append(f"Standort: {loc}")
            else:
                location_parts = [part for part in re.split(r"[\s,-]+", loc) if len(part) >= 4]
                if any(part in text for part in location_parts):
                    score += 12
                    reasons.append("Standort ähnlich")
                else:
                    score -= 10

        negative_hits = [term for term in negative_terms if term in text]
        if negative_hits:
            score -= min(len(negative_hits) * 18, 45)
            reasons.append("Irrelevanz-Signal")

        if len(context) < 20 and kw and loc:
            score -= 15

        add_result(results, parsed, profile, score, high_threshold, medium_threshold, reasons, fallback="Instagram-Profil")

    results.sort(key=lambda item: item.get("score", 0), reverse=True)
    return results


def general_profile_filter(profiles, keyword, location, strength, platform):
    """Allgemeines Lead-Scoring für LinkedIn/Facebook/etc. ohne Instagram-spezifisches Influencer-Rating."""
    kw = (keyword or "").strip().lower()
    loc = (location or "").strip().lower()
    key = platform_key(platform)
    label = platform_label(key)

    business_terms = [
        "official", "company", "firma", "gmbh", "ug", "ag", "inc", "ltd", "llc", "studio",
        "agentur", "agency", "beratung", "consulting", "service", "services", "praxis", "clinic",
        "salon", "shop", "store", "restaurant", "hotel", "fitness", "gym", "coach", "team",
        "founder", "owner", "ceo", "geschäftsführer", "kontakt", "contact", "website", "termin",
        "buchen", "booking", "opening", "öffnungszeiten", "adresse", "location",
    ]
    negative_terms = [
        "job", "jobs", "karriere", "career", "hiring", "vacancy", "event", "events", "post",
        "posts", "video", "videos", "watch", "group", "groups", "marketplace", "help", "login",
        "not found", "page isn't available", "seite nicht gefunden",
    ]

    thresholds = {
        "strict": (68, 48),
        "balanced": (52, 34),
        "loose": (38, 22),
    }
    if key == "linkedin":
        # LinkedIn: Personen + Firmen, aber bewusst strenger gegen Posts/Directory/Fake-Treffer.
        thresholds = {
            "strict": (72, 54),
            "balanced": (58, 42),
            "loose": (46, 30),
        }
    high_threshold, medium_threshold = thresholds.get(strength, thresholds["balanced"])

    results = []
    for profile in profiles:
        parsed = parse_social_profile(profile.get("url"), key)
        if not parsed:
            continue

        context = (profile.get("context") or "").lower()
        text = f"{parsed['username']} {parsed.get('profile_name', '')} {context}"
        score = 8
        reasons = [label]

        if key == "linkedin":
            if parsed.get("profile_name", "").lower().startswith("company/"):
                score += 18
                reasons.append("Company-Page")
            elif parsed.get("profile_name", "").lower().startswith("in/"):
                score += 14
                reasons.append("Personenprofil")

        biz_hits = [term for term in business_terms if term in text]
        if biz_hits:
            score += min(len(biz_hits) * 7, 28)
            reasons.append("Business-Signal")

        if kw:
            keyword_parts = [part for part in re.split(r"\s+", kw) if len(part) >= 3]
            if kw in text:
                score += 32
                reasons.append(f"Keyword: {kw}")
            elif any(part in text for part in keyword_parts):
                score += 16
                reasons.append("Keyword ähnlich")
            else:
                score -= 12

        if loc:
            if loc in text:
                score += 24
                reasons.append(f"Standort: {loc}")
            else:
                location_parts = [part for part in re.split(r"[\s,-]+", loc) if len(part) >= 4]
                if any(part in text for part in location_parts):
                    score += 12
                    reasons.append("Standort ähnlich")
                else:
                    score -= 8

        negative_hits = [term for term in negative_terms if term in text]
        if negative_hits:
            score -= min(len(negative_hits) * 14, 40)
            reasons.append("Irrelevanz-Signal")

        # Profil selbst ist valide, aber ohne Keyword/Ort/Business bei Nicht-Instagram eher schwach.
        if kw and loc and not any(reason.startswith("Keyword") for reason in reasons) and not any(reason.startswith("Standort") for reason in reasons):
            score -= 10

        add_result(results, parsed, profile, score, high_threshold, medium_threshold, reasons, fallback=f"{label}-Profil")

    results.sort(key=lambda item: item.get("score", 0), reverse=True)
    return results


def add_result(results, parsed, profile, score, high_threshold, medium_threshold, reasons, fallback):
    score = max(0, min(100, int(round(score))))
    if score >= high_threshold:
        relevance = "high"
    elif score >= medium_threshold:
        relevance = "medium"
    else:
        return

    results.append({
        "url": parsed["url"],
        "username": parsed["username"],
        "profile_name": parsed.get("profile_name", parsed["username"]),
        "platform": parsed["platform"],
        "platform_label": platform_label(parsed["platform"]),
        "relevance": relevance,
        "score": score,
        "reason": ", ".join(dict.fromkeys(reasons[:4])) if reasons else fallback,
    })


if __name__ == "__main__":
    eel.start("index.html", size=(1280, 800), port=0)
