from flask import Blueprint, render_template, request, send_from_directory
import pandas as pd
import os, re, json, random, traceback
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
from time import sleep, time
import chromedriver_autoinstaller

facebook_blueprint = Blueprint('facebook', __name__,
                               template_folder='templates',
                               static_folder='static')

COOKIE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'cookies')
os.makedirs(COOKIE_DIR, exist_ok=True)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) Gecko/20100101 Firefox/127.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
]


def _rand_sleep(a=0.5, b=2.0):
    sleep(random.uniform(a, b))


def _build_options():
    options = Options()
    headless = os.getenv('FB_HEADLESS', 'false').lower() == 'true'
    if headless:
        options.add_argument("--headless=new")

    ua = random.choice(USER_AGENTS)
    options.add_argument(f"--user-agent={ua}")
    options.add_argument("--start-maximized")
    options.add_argument("--disable-infobars")
    options.add_argument("--log-level=3")
    options.add_argument("--disable-blink-features=AutomationControlled")
    options.add_argument("--disable-gpu")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-notifications")
    options.add_argument("--disable-popup-blocking")
    options.add_argument("--lang=vi-VN")
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option("useAutomationExtension", False)
    options.add_experimental_option("prefs", {
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False,
        "profile.default_content_setting_values.notifications": 2,
    })

    chrome_binary = None
    standard_paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Google\Chrome\Application\chrome.exe"),
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium",
    ]
    for path in standard_paths:
        if path and os.path.exists(path):
            chrome_binary = path
            break

    if not chrome_binary:
        playwright_dir = os.path.join(os.environ.get("USERPROFILE", ""), r"AppData\Local\ms-playwright")
        if os.path.exists(playwright_dir):
            for folder in sorted(os.listdir(playwright_dir), reverse=True):
                if folder.startswith("chromium-"):
                    candidate = os.path.join(playwright_dir, folder, "chrome-win64", "chrome.exe")
                    if os.path.exists(candidate):
                        chrome_binary = candidate
                        break

    if not chrome_binary:
        import subprocess
        try:
            result = subprocess.run(["which", "google-chrome"], capture_output=True, text=True)
            if result.stdout.strip():
                chrome_binary = result.stdout.strip()
        except:
            pass

    if not chrome_binary:
        for base in ["/root/.cache/ms-playwright", "/home"]:
            for root, dirs, files in os.walk(base):
                for d in dirs:
                    if d.startswith("chromium-"):
                        candidate = os.path.join(root, d, "chrome-linux", "chrome")
                        if os.path.exists(candidate):
                            chrome_binary = candidate
                            break
                if chrome_binary:
                    break
            if chrome_binary:
                break

    if chrome_binary:
        options.binary_location = chrome_binary
    return options


def _apply_stealth(browser):
    browser.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1,2,3,4,5]});
            Object.defineProperty(navigator, 'languages', {get: () => ['vi-VN', 'vi', 'en-US', 'en']});
            Object.defineProperty(navigator, 'platform', {get: () => 'Win32'});
            Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
            Object.defineProperty(navigator, 'deviceMemory', {get: () => 8});
            window.chrome = {runtime: {}};
            Object.defineProperty(navigator, 'connection', {get: () => ({rtt: 100, downlink: 10, effectiveType: '4g'})});
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ? Promise.resolve({state: Notification.permission}) : originalQuery(parameters)
            );
        """
    })


def _cookie_path(email):
    safe = re.sub(r'[^a-zA-Z0-9]', '_', email)
    return os.path.join(COOKIE_DIR, f'{safe}.json')


def _save_cookies(browser, email):
    try:
        cookies = browser.get_cookies()
        fb_cookies = [c for c in cookies if 'facebook' in c.get('domain', '') or c.get('name', '').startswith('c_')]
        with open(_cookie_path(email), 'w', encoding='utf-8') as f:
            json.dump(fb_cookies, f)
        print(f"[FB] Da luu {len(fb_cookies)}/{len(cookies)} cookies cho {email}")
    except Exception as e:
        print(f"[FB] Khong the luu cookies: {e}")


def _load_cookies(browser, email):
    path = _cookie_path(email)
    if not os.path.exists(path):
        return False
    try:
        with open(path, 'r', encoding='utf-8') as f:
            cookies = json.load(f)
        for cookie in cookies:
            try:
                browser.add_cookie(cookie)
            except:
                pass
        print(f"[FB] Da load {len(cookies)} cookies cho {email}")
        return True
    except Exception as e:
        print(f"[FB] Khong the load cookies: {e}")
        return False


def _is_logged_in(browser):
    try:
        current_url = browser.current_url.lower()
        if 'login' in current_url or 'checkpoint' in current_url:
            return False
        browser.find_element(By.CSS_SELECTOR, '[aria-label="Facebook"], [data-pagelet="FBPagelet"], [role="navigation"]')
        return True
    except:
        pass
    try:
        browser.find_element(By.CSS_SELECTOR, 'div[data-pagelet^="Feed"], div[data-pagelet^="Stories"]')
        return True
    except:
        pass
    try:
        cookies = browser.get_cookies()
        for c in cookies:
            if c.get('name') == 'c_user' and c.get('value', '0') != '0':
                return True
    except:
        pass
    return False


def _detect_challenge(browser):
    try:
        page = browser.page_source.lower()
        if 'checkpoint' in browser.current_url.lower():
            return "checkpoint"
        if 'two_factor' in page or '2fa' in page or 'xác thực' in page:
            return "2fa"
        if 'captcha' in page or 'recaptcha' in page or 'hcaptcha' in page:
            return "captcha"
        selectors = [
            'iframe[src*="recaptcha"]',
            'iframe[src*="hcaptcha"]',
            'div[data-testid="checkpoint"]',
            'form[action*="checkpoint"]',
            '#approvals_code',
            'input[name="approvals_code"]',
            'input[placeholder*="code" i]',
            'input[placeholder*="mã" i]',
        ]
        for sel in selectors:
            if browser.find_elements(By.CSS_SELECTOR, sel):
                return "challenge"
    except:
        pass
    return None


def _dismiss_popups(browser):
    dismissed = 0
    popup_selectors = [
        'div[aria-label="Close"][role="button"], div[aria-label="Đóng"][role="button"]',
        'div[aria-label="Close"] svg, div[aria-label="Đóng"] svg',
        '[data-pagelet="RightRail"] div[aria-label="Close"]',
        'div[role="dialog"] div[aria-label="Close"]',
        'div[role="dialog"] div[aria-label="Đóng"]',
    ]
    for sel in popup_selectors:
        try:
            els = browser.find_elements(By.CSS_SELECTOR, sel)
            for el in els:
                try:
                    parent = el.find_element(By.XPATH, '..')
                    parent.click()
                    dismissed += 1
                except:
                    try:
                        el.click()
                        dismissed += 1
                    except:
                        pass
        except:
            pass
    if dismissed > 0:
        print(f"[FB] Da dong {dismissed} popup")
        _rand_sleep(0.5, 1)


def _login_facebook(browser, email, password):
    print("[FB] Dang mo facebook.com...")
    browser.get("https://www.facebook.com")
    _rand_sleep(2, 3)

    try:
        _load_cookies(browser, email)
        browser.get("https://www.facebook.com")
        _rand_sleep(2, 3)
        if _is_logged_in(browser):
            print("[FB] Dang nhap bang cookies thanh cong!")
            return True
    except:
        pass

    print("[FB] Cookies khong dung, tien hanh dang nhap moi...")

    browser.get("https://www.facebook.com")
    _rand_sleep(2, 3)

    try:
        cookie_btn = WebDriverWait(browser, 5).until(
            EC.element_to_be_clickable((By.XPATH, '//button[contains(., "Cho phép") or contains(., "Chấp nhận") or contains(., "Accept") or contains(., "Allow all") or contains(., "Allow")]'))
        )
        cookie_btn.click()
        print("[FB] Da dong cookie banner")
        _rand_sleep(1, 2)
    except:
        pass

    email_selectors = [
        (By.ID, "email"),
        (By.NAME, "email"),
        (By.CSS_SELECTOR, "input[name='email']"),
        (By.CSS_SELECTOR, "input[autocomplete='username']"),
        (By.XPATH, "//input[contains(@placeholder, 'Email') or contains(@placeholder, 'Số điện thoại') or contains(@placeholder, 'email') or contains(@placeholder, 'phone')]"),
    ]

    email_el = None
    for by, val in email_selectors:
        try:
            email_el = WebDriverWait(browser, 5).until(EC.element_to_be_clickable((by, val)))
            if email_el:
                break
        except:
            continue

    if not email_el:
        try:
            continue_btn = browser.find_element(By.XPATH, '//span[contains(text(), "Tiếp tục") or contains(text(), "Continue")]')
            continue_btn.click()
            print("[FB] Da bam 'Tiep tuc'")
            _rand_sleep(2, 3)
        except:
            pass
        for by, val in email_selectors:
            try:
                email_el = WebDriverWait(browser, 8).until(EC.element_to_be_clickable((by, val)))
                if email_el:
                    break
            except:
                continue

    if not email_el:
        raise Exception("Khong tim thay o nhap email. Facebook co the da thay doi giao dien.")

    email_el.clear()
    _rand_sleep(0.3, 0.8)
    for char in email:
        email_el.send_keys(char)
        sleep(random.uniform(0.02, 0.08))
    print("[FB] Da nhap email")
    _rand_sleep(1, 2)

    pass_selectors = [
        (By.ID, "pass"),
        (By.NAME, "pass"),
        (By.CSS_SELECTOR, "input[name='pass']"),
        (By.CSS_SELECTOR, "input[autocomplete='current-password']"),
        (By.CSS_SELECTOR, "input[type='password']"),
    ]

    pass_el = None
    for by, val in pass_selectors:
        try:
            pass_el = browser.find_element(by, val)
            if pass_el:
                break
        except:
            continue

    if not pass_el:
        raise Exception("Khong tim thay o nhap mat khau.")

    pass_el.clear()
    _rand_sleep(0.3, 0.8)
    for char in password:
        pass_el.send_keys(char)
        sleep(random.uniform(0.02, 0.08))
    print("[FB] Da nhap mat khau")
    _rand_sleep(0.5, 1)

    login_btn_selectors = [
        (By.CSS_SELECTOR, "button[type='submit']"),
        (By.CSS_SELECTOR, "button[name='login']"),
        (By.XPATH, "//button[contains(., 'Đăng nhập') or contains(., 'Log in')]"),
    ]
    clicked = False
    for by, val in login_btn_selectors:
        try:
            btn = browser.find_element(by, val)
            btn.click()
            clicked = True
            print("[FB] Da bam nut dang nhap")
            break
        except:
            continue
    if not clicked:
        pass_el.send_keys(Keys.ENTER)
        print("[FB] Da nhan Enter de dang nhap")

    print("[FB] Dang cho xac thuc (toi da 180 giay)...")
    start = time()
    logged_in = False
    challenge_notified = False
    while time() - start < 180:
        if _is_logged_in(browser):
            logged_in = True
            break

        challenge = _detect_challenge(browser)
        if challenge and not challenge_notified:
            challenge_notified = True
            print(f"[FB] Phat hien {challenge}! Can xu ly thu cong.")
            if not challenge_notified:
                try:
                    sp = os.path.join("static/downloads", f"fb_challenge_{int(time())}.png")
                    browser.save_screenshot(sp)
                    print(f"[FB] Da chup anh challenge: {sp}")
                except:
                    pass

        try:
            current = browser.current_url.lower()
            if 'checkpoint' in current:
                print(f"[FB] Gap checkpoint! (da cho {int(time() - start)}s)")
            elif 'login' not in current and 'checkpoint' not in current:
                _dismiss_popups(browser)
                if _is_logged_in(browser):
                    logged_in = True
                    break
        except:
            pass
        sleep(2)

    if logged_in:
        _save_cookies(browser, email)
        _dismiss_popups(browser)
        print("[FB] Dang nhap thanh cong!")
        return True
    else:
        raise Exception("Dang nhap that bai hoac vuot qua thoi gian cho. Vui long kiem tra tai khoan hoac thu lai sau.")


def _try_find_posts(browser):
    selectors = [
        '[role="article"]',
        'div[data-pagelet^="FeedUnit"]',
        'div[data-pagelet^="MinervaFeedUnit"]',
        'div.x1yztbdb:not([data-pagelet])',
        'div[data-ad-render-target="FeedUnit"]',
        'div[data-testid="fbfeed_story"]',
        'div[id^="feed_stream"] div[data-store]',
        'div[data-pagelet="Root"] div[style*="flex"] > div > div > div',
    ]
    for sel in selectors:
        try:
            els = browser.find_elements(By.CSS_SELECTOR, sel)
            if len(els) > 0:
                print(f"[FB] Tim thay {len(els)} bai viet voi selector: {sel}")
                return els
        except:
            continue
    return []


def _extract_uid(author_href):
    if not author_href:
        return "N/A"
    m = re.search(r'id=(\d+)', author_href)
    if m:
        return m.group(1)
    m = re.search(r'/user/(\d+)', author_href)
    if m:
        return m.group(1)
    m = re.search(r'facebook\.com/([^/?#]+)', author_href)
    if m:
        return m.group(1)
    return "N/A"


def _extract_post_time(div):
    time_keywords = ["phut", "gio", "ngay", "thang", "nam",
                     "minute", "hour", "day", "ngày", "giờ", "phút", "tuần", "week",
                     "vừa xong", "just now", "now", "hôm qua", "yesterday", "trước", "ago"]
    skip_labels = {"hide or report this", "options", "share", "more", "view information about identity badges",
                   "author", "author, view badge details"}
    try:
        t0 = time()
        for el in div.find_elements(By.XPATH, './/time[@datetime]'):
            dt = el.get_attribute("datetime")
            txt = (el.text or "").strip()
            return dt or txt or ""
        for el in div.find_elements(By.XPATH, './/a[contains(@href, "/groups/")]//span'):
            txt = el.text.strip()
            if txt and any(kw in txt.lower() for kw in time_keywords):
                return txt
        for el in div.find_elements(By.XPATH, './/span[string-length(text())<40]'):
            txt = el.text.strip()
            if not txt or len(txt) > 35:
                continue
            lower = txt.lower()
            if any(s in lower for s in skip_labels):
                continue
            if any(kw in lower for kw in time_keywords):
                return txt
    except:
        pass
    return ""


def _extract_reactions(div):
    reactions = {"like": 0, "yeu_thich": 0, "haha": 0, "wow": 0, "thuong": 0, "phan_no": 0}
    try:
        for el in div.find_elements(By.XPATH, './/*[@aria-label]'):
            label = (el.get_attribute("aria-label") or "").strip()
            if not label or len(label) > 80:
                continue
            lower = label.lower()
            if "hide or report" in lower or "options" in lower or "share" in lower:
                continue
            if "thích" in lower or "like" in lower:
                reactions["like"] = 1
            if "yêu thích" in lower or "love" in lower:
                reactions["yeu_thich"] = 1
            if "haha" in lower:
                reactions["haha"] = 1
            if "wow" in lower:
                reactions["wow"] = 1
            if "thương" in lower or "care" in lower:
                reactions["thuong"] = 1
            if "phẫn nộ" in lower or "angry" in lower:
                reactions["phan_no"] = 1
    except:
        pass
    return reactions


def _extract_media(div):
    media_urls = []
    try:
        imgs = div.find_elements(By.CSS_SELECTOR, 'img[src*="scontent" i], img[src*="fbcdn" i]')
        for img in imgs:
            src = img.get_attribute("src")
            if src and src not in media_urls:
                media_urls.append(src)
    except:
        pass
    return " | ".join(media_urls[:10]) if media_urls else ""


def _extract_comments(div):
    try:
        see_more_comments = div.find_elements(By.XPATH, './/span[contains(text(), "Xem thêm bình luận") or contains(text(), "View more comments")]')
        if see_more_comments:
            driver = div.parent
            for btn in see_more_comments[:3]:
                try:
                    driver.execute_script("arguments[0].click();", btn)
                    sleep(0.5)
                except:
                    pass

        comments = []
        ul_elements = div.find_elements(By.CSS_SELECTOR, 'ul[class*="comment"]')
        if ul_elements:
            comment_items = ul_elements[0].find_elements(By.TAG_NAME, 'li')
            for item in comment_items[:5]:
                try:
                    author_el = item.find_element(By.TAG_NAME, 'a')
                    author = author_el.text.strip() or "N/A"
                    spans = item.find_elements(By.TAG_NAME, 'span')
                    text = ""
                    for span in spans:
                        t = span.text.strip()
                        if t and len(t) > len(text):
                            text = t
                    if text:
                        comments.append(f"{author}: {text[:200]}")
                except:
                    pass

        return " | ".join(comments[:5]) if comments else ""
    except:
        return ""


def _get_author_name(div):
    try:
        skip_texts = {"thích", "bình luận", "chia sẻ", "like", "comment", "share", "follow",
                      "hide or report this", "author", "author, view badge details"}
        skip_hrefs = {"/photos/", "/videos/", "/sharer/", "/hashtag/", "/policy/"}

        candidates = []
        for a in div.find_elements(By.TAG_NAME, "a"):
            href = (a.get_attribute("href") or "").split('?')[0].rstrip('/')
            text = a.text.strip()
            if not href or not text or len(text) <= 1:
                continue
            if any(p in href for p in skip_hrefs):
                continue
            if text.lower().strip(",.!? ") in skip_texts:
                continue
            if any(ch.isdigit() for ch in text) and len(text) < 12:
                continue
            if 'facebook.com' not in href and 'fb.com' not in href:
                continue
            candidates.append((len(text), text, href))

        if not candidates:
            for h in div.find_elements(By.CSS_SELECTOR, 'h2, h3, h4, strong'):
                parent_a = h.find_element(By.XPATH, '..') if h.tag_name in ('h2','h3','h4') else None
                if parent_a and parent_a.tag_name == 'a':
                    href = parent_a.get_attribute("href") or ""
                    text = h.text.strip()
                    if text and 'facebook.com' in href:
                        return text, href
            return "", ""

        candidates.sort(key=lambda x: -x[0])
        _, name, url = candidates[0]
        return name, url
    except:
        pass
    return "", ""


def _js_get_post_time(driver, div):
    try:
        return driver.execute_script("""
            var el = arguments[0];
            var timeEl = el.querySelector('time');
            if (timeEl && timeEl.getAttribute('datetime')) return timeEl.getAttribute('datetime');
            var skip = /hide|report|options|share|badge|identity|author/i;
            var all = el.querySelectorAll('a, span, strong');
            for (var i = 0; i < all.length; i++) {
                var t = all[i].textContent.trim();
                if (!t || skip.test(t)) continue;
                if (/\\d+\\s*(phút|giờ|ngày|tháng|năm|minute|hour|day|tuần|week|trước|ago)/i.test(t)) return t;
                if (/vừa xong|just now|now|hôm qua|yesterday/i.test(t)) return t;
            }
            return '';
        """, div)
    except:
        return ""


def _extract_post_text(div, author_name=""):
    try:
        post_text = ""
        for d in div.find_elements(By.CSS_SELECTOR, '[dir="auto"]'):
            txt = d.text.strip()
            if txt and txt != author_name and len(txt) > len(post_text):
                post_text = txt
        return post_text
    except:
        return ""


def _get_engagement(div):
    try:
        all_text = div.text
        like_count = 0
        comment_count = 0
        share_count = 0
        nums_like = re.findall(r'(\d[\d,.]*)\s*(người|người)?\s*(thích|like)', all_text, re.I)
        for n, _, _ in nums_like:
            like_count = max(like_count, int(n.replace('.', '').replace(',', '')))
        nums_cmt = re.findall(r'(\d[\d,.]*)\s*(bình luận|comment|bl|cmt)', all_text, re.I)
        for n, _ in nums_cmt:
            comment_count = max(comment_count, int(n.replace('.', '').replace(',', '')))
        nums_share = re.findall(r'(\d[\d,.]*)\s*(chia sẻ|share)', all_text, re.I)
        for n, _ in nums_share:
            share_count = max(share_count, int(n.replace('.', '').replace(',', '')))
        return like_count, comment_count, share_count
    except:
        return 0, 0, 0


@facebook_blueprint.route('/', methods=['GET', 'POST'])
def index():
    elapsed_time = None
    file_path = None
    error = None
    record_count = 0

    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        target_url = request.form.get('target_url', '')
        keyword = request.form.get('keyword', '').strip()
        crawl_comments = request.form.get('crawl_comments') == 'on'
        crawl_media = request.form.get('crawl_media') == 'on'
        max_posts_input = request.form.get('max_posts', '200')
        try:
            MAX_POSTS = int(max_posts_input)
            if MAX_POSTS < 1:
                MAX_POSTS = 200
        except ValueError:
            MAX_POSTS = 200

        match = re.search(r'/groups/([^/?#]+)', target_url)
        target_id = match.group(1) if match else "unknown"
        target_id = re.sub(r'[\\/*?:"<>|\s]', '_', target_id)[:80]
        win_reserved = {"con", "prn", "aux", "nul", "com1","com2","com3","com4","com5","com6","com7","com8","com9","lpt1","lpt2","lpt3","lpt4","lpt5","lpt6","lpt7","lpt8","lpt9"}
        if target_id.lower() in win_reserved:
            target_id = f"fb_{target_id}"

        start_time = time()
        browser = None

        try:
            chromedriver_autoinstaller.install()
            options = _build_options()
            browser = webdriver.Chrome(options=options)
            _apply_stealth(browser)

            try:
                _login_facebook(browser, email, password)
            except Exception as login_err:
                err_msg = str(login_err).lower()
                if 'checkpoint' in err_msg or 'captcha' in err_msg or 'xac thuc' in err_msg or not _is_logged_in(browser):
                    print(f"[FB] Login that bai ({login_err}), thu lai voi che do co GUI...")
                    browser.quit()
                    os.environ['FB_HEADLESS'] = 'false'
                    options = _build_options()
                    options.add_argument("--window-size=1280,900")
                    browser = webdriver.Chrome(options=options)
                    _apply_stealth(browser)
                    print("[FB] Vui long dang nhap thu cong trong cua so trinh duyet...")
                    print("[FB] Ban co 180 giay de hoan tat xac thuc (captcha/2FA).")
                    browser.get("https://www.facebook.com")
                    login_success = False
                    for _ in range(180):
                        sleep(1)
                        if _is_logged_in(browser):
                            login_success = True
                            break
                        challenge = _detect_challenge(browser)
                        if challenge and int(time()) % 10 == 0:
                            print(f"[FB] Dang cho xu ly {challenge}...")
                    if login_success:
                        _save_cookies(browser, email)
                        print("[FB] Dang nhap thu cong thanh cong!")
                    else:
                        raise Exception("Dang nhap thu cong that bai hoac qua thoi gian cho.")
                else:
                    raise login_err

            print(f"[FB] Dang truy cap: {target_url}")
            browser.get(target_url)
            _rand_sleep(5, 7)

            _dismiss_popups(browser)

            if keyword:
                try:
                    search_input = WebDriverWait(browser, 10).until(
                        EC.presence_of_element_located((By.CSS_SELECTOR, 'input[placeholder*="tìm" i], input[placeholder*="search" i]'))
                    )
                    search_input.clear()
                    _rand_sleep(0.3, 0.8)
                    for char in keyword:
                        search_input.send_keys(char)
                        sleep(random.uniform(0.02, 0.05))
                    _rand_sleep(0.5, 1)
                    search_input.send_keys(Keys.ENTER)
                    _rand_sleep(5, 7)
                    print(f"[FB] Da tim kiem tu khoa: {keyword}")
                except:
                    print("[FB] Khong tim thay o tim kiem, tiep tuc scroll...")

            user_data = []
            seen_posts = set()
            no_new_count = 0
            total_scrolls = 60 if MAX_POSTS > 200 else 30

            for scroll_idx in range(total_scrolls):
                print(f"[FB] Cuon trang lan {scroll_idx + 1}/30...")
                browser.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                _rand_sleep(3, 5)

                post_divs = _try_find_posts(browser)
                print(f"[FB] Tim thay {len(post_divs)} bai viet...")

                new_found = 0
                for div in post_divs:
                    try:
                        author_name, author_href = _get_author_name(div)
                        if not author_href or not author_name:
                            continue

                        uid = _extract_uid(author_href)
                        post_text = _extract_post_text(div, author_name)
                        post_time = _extract_post_time(div)
                        if not post_time:
                            post_time = _js_get_post_time(browser, div)

                        post_id = (uid, post_text[:100]) if post_text else (uid, author_name)
                        if post_id in seen_posts:
                            continue
                        seen_posts.add(post_id)

                        reactions = _extract_reactions(div)
                        like_count, comment_count, share_count = _get_engagement(div)
                        media_str = _extract_media(div) if crawl_media else ""
                        comments_str = _extract_comments(div) if crawl_comments else ""

                        row = {
                            "UID": uid,
                            "Tên người dùng": author_name,
                            "Đường dẫn": author_href,
                            "Thời gian đăng bài": post_time,
                            "Nội dung bài viết": post_text,
                            "Like": reactions["like"],
                            "Yêu thích": reactions["yeu_thich"],
                            "Haha": reactions["haha"],
                            "Wow": reactions["wow"],
                            "Thương thương": reactions["thuong"],
                            "Phẫn nộ": reactions["phan_no"],
                            "Tổng reaction": like_count,
                            "Số bình luận": comment_count,
                            "Số chia sẻ": share_count,
                        }
                        if crawl_media:
                            row["Media URLs"] = media_str
                        if crawl_comments:
                            row["Bình luận (top)"] = comments_str

                        user_data.append(row)
                        new_found += 1
                        print(f"[FB] Da luu #{len(user_data)}: {author_name}")

                        if len(user_data) >= MAX_POSTS:
                            break
                    except:
                        continue

                if len(user_data) >= MAX_POSTS:
                    print(f"[FB] Da dat toi da {MAX_POSTS} bai viet, dung lai.")
                    break

                if new_found == 0:
                    no_new_count += 1
                    print(f"[FB] Khong co bai viet moi (lan {no_new_count}/5)")
                    if no_new_count >= 5:
                        print("[FB] Khong con bai viet moi, dung lai.")
                        break
                else:
                    no_new_count = 0

            output_dir = "static/downloads"
            os.makedirs(output_dir, exist_ok=True)
            csv_file = os.path.join(output_dir, f"facebook_{target_id}.csv")

            new_df = pd.DataFrame(user_data)
            if not new_df.empty:
                new_df.drop_duplicates(subset=["UID"], inplace=True)

            if os.path.exists(csv_file) and os.path.getsize(csv_file) > 0:
                try:
                    old_df = pd.read_csv(csv_file)
                    combined_df = pd.concat([new_df, old_df], ignore_index=True)
                    combined_df.drop_duplicates(subset=["UID"], inplace=True)
                except Exception:
                    combined_df = new_df
            else:
                combined_df = new_df

            try:
                abs_path = os.path.abspath(csv_file)
                combined_df.to_csv(abs_path, index=False, encoding="utf-8-sig")
            except Exception as file_err:
                safe_name = re.sub(r'[^\w\-\.]', '_', f"{prefix}_{target_id}.csv")
                csv_file = os.path.join(output_dir, safe_name)
                combined_df.to_csv(csv_file, index=False, encoding="utf-8-sig")
            elapsed_time = round(time() - start_time, 2)
            file_path = os.path.basename(csv_file)
            record_count = len(combined_df)
            print(f"[FB] Hoan thanh! {record_count} bai viet trong {elapsed_time}s")

        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            print(f"[FB] LOI: {error}")
            traceback.print_exc()
            if browser:
                try:
                    error_dir = "static/downloads"
                    os.makedirs(error_dir, exist_ok=True)
                    sp = os.path.join(error_dir, "facebook_error.png")
                    browser.save_screenshot(sp)
                    print(f"[FB] Da chup anh loi: {sp}")
                except:
                    pass

        finally:
            if browser:
                browser.quit()

    return render_template('facebook.html', elapsed_time=elapsed_time, file_path=file_path, error=error, record_count=record_count)


@facebook_blueprint.route('/downloads/<filename>')
def download_file(filename):
    download_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'static', 'downloads')
    return send_from_directory(download_dir, filename, as_attachment=True)
