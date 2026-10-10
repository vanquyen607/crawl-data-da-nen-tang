import os, re, time, json, random
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')
COOKIE_DIR = os.path.join(BASE_DIR, 'cookies')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)
os.makedirs(COOKIE_DIR, exist_ok=True)

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
]


def _save_cookies(context, username):
    fp = os.path.join(COOKIE_DIR, f'instagram_{username}.json')
    cookies = context.cookies()
    with open(fp, 'w', encoding='utf-8') as f:
        json.dump(cookies, f, indent=2)
    print(f'[IG] Da luu cookie cho {username}')
    return True


def _load_cookies(context, username):
    fp = os.path.join(COOKIE_DIR, f'instagram_{username}.json')
    if not os.path.exists(fp):
        return False
    try:
        with open(fp, 'r', encoding='utf-8') as f:
            cookies = json.load(f)
        context.add_cookies(cookies)
        print(f'[IG] Da load cookie cho {username}')
        return True
    except Exception as e:
        print(f'[IG] Loi load cookie: {e}')
        return False


def _login(context, page, ig_username, ig_password):
    print('[IG] Dang dang nhap...')
    page.goto('https://www.instagram.com/', timeout=30000, wait_until='domcontentloaded')
    page.wait_for_timeout(3000)

    if 'login' not in page.url.lower():
        print('[IG] Da dang nhap tu cookie')
        return None

    try:
        username_input = page.query_selector('input[name="username"]')
        password_input = page.query_selector('input[name="password"]')
        if not username_input or not password_input:
            return 'Khong tim thay form dang nhap Instagram.'

        username_input.fill(ig_username)
        time.sleep(1)
        password_input.fill(ig_password)
        time.sleep(1)

        login_btn = page.query_selector('button[type="submit"]')
        if login_btn:
            login_btn.click()
            page.wait_for_timeout(5000)

        if 'login' in page.url.lower():
            try:
                err_el = page.query_selector('p[role="alert"], #slfErrorAlert, ._ab2z')
                err_text = err_el.inner_text() if err_el else ''
                if err_text:
                    return f'Dang nhap that bai: {err_text.strip()}'
            except:
                pass
            return 'Sai ten dang nhap hoac mat khau.'

        print('[IG] Dang nhap thanh cong')
        _save_cookies(context, ig_username)
        return None
    except Exception as e:
        return f'Loi dang nhap: {str(e)}'


def _intercept_hashtag_data(page, hashtag, max_posts):
    """Scrape Instagram hashtag page for post links and metadata."""
    posts = []
    url = f'https://www.instagram.com/explore/tags/{hashtag}/'
    page.goto(url, timeout=60000, wait_until='domcontentloaded')
    page.wait_for_timeout(5000)

    if 'login' in page.url.lower():
        return posts

    for _ in range(8):
        page.evaluate('window.scrollBy(0, 1000)')
        page.wait_for_timeout(2000)

    try:
        result = page.evaluate('''() => {
            const items = [];
            const seen = new Set();

            const allLinks = document.querySelectorAll('a');
            for (const a of allLinks) {
                const href = a.getAttribute('href') || '';
                if (href.startsWith('/p/') && !seen.has(href)) {
                    seen.add(href);
                    let caption = '', imgUrl = '', username = '';
                    const img = a.querySelector('img[alt]');
                    if (img) {
                        const alt = (img.getAttribute('alt') || '').trim();
                        if (alt.length > 5) caption = alt;
                        imgUrl = img.getAttribute('src') || '';
                    }
                    const article = a.closest('article');
                    if (article) {
                        const userA = article.querySelector('a[href^="/"]:not([href*="/p/"])');
                        if (userA) username = (userA.getAttribute('href') || '').replace(/^\\//, '');
                    }
                    items.push({ href, caption: caption.slice(0,500), imgUrl, username });
                }
            }
            return items;
        }''')
        seen = set()
        for item in result:
            if len(posts) >= max_posts:
                break
            post_url = f'https://www.instagram.com{item["href"]}'
            if post_url in seen:
                continue
            seen.add(post_url)
            posts.append({
                'Username': item['username'] or '',
                'Post URL': post_url,
                'Caption': item['caption'] or '',
                'Likes': '',
                'Comments': '',
                'Image URL': item['imgUrl'] or '',
                'Hashtag': hashtag,
            })
    except Exception as e:
        print(f'[IG] JS evaluate error: {e}')

    if not posts:
        try:
            html = page.content()
            import re
            urls = re.findall(r'/p/([A-Za-z0-9_-]+)', html)
            seen = set()
            for pid in urls:
                if len(posts) >= max_posts:
                    break
                post_url = f'https://www.instagram.com/p/{pid}/'
                if post_url in seen:
                    continue
                seen.add(post_url)
                posts.append({
                    'Username': '', 'Post URL': post_url,
                    'Caption': '', 'Likes': '', 'Comments': '',
                    'Image URL': '', 'Hashtag': hashtag,
                })
        except Exception as e:
            print(f'[IG] Regex fallback error: {e}')

    return posts


def scrape_hashtag(hashtag, max_posts=50, ig_username=None, ig_password=None):
    if not ig_username:
        ig_username = os.getenv('IG_USERNAME', '')
    if not ig_password:
        ig_password = os.getenv('IG_PASSWORD', '')

    posts = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            '--no-sandbox', '--disable-blink-features=AutomationControlled',
        ])
        context = browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            viewport={'width': 1280, 'height': 800},
            locale='en-US',
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        login_err = 'Vui lòng nhập tên đăng nhập Instagram.'
        if ig_username:
            login_err = None
            if _load_cookies(context, ig_username):
                page.goto('https://www.instagram.com/', timeout=15000, wait_until='domcontentloaded')
                page.wait_for_timeout(2000)
                if 'login' in page.url.lower():
                    print('[IG] Cookie het han, dang nhap lai...')
                    login_err = _login(context, page, ig_username, ig_password)
                else:
                    print('[IG] Cookie con hieu luc')
            else:
                login_err = _login(context, page, ig_username, ig_password)

        if login_err:
            browser.close()
            return [], login_err

        try:
            posts = _intercept_hashtag_data(page, hashtag, max_posts)
        except Exception as e:
            print(f'[IG] Loi scrape: {e}')
            browser.close()
            return posts, str(e)

        browser.close()

    msg = None if posts else 'Khong tim thay bai viet nao.'
    return posts, msg


def scrape_profile(username, max_posts=30, ig_username=None, ig_password=None):
    if not ig_username:
        ig_username = os.getenv('IG_USERNAME', '')
    if not ig_password:
        ig_password = os.getenv('IG_PASSWORD', '')

    posts = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            '--no-sandbox', '--disable-blink-features=AutomationControlled',
        ])
        context = browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            viewport={'width': 1280, 'height': 800},
            locale='en-US',
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        login_err = 'Vui lòng nhập tên đăng nhập Instagram.'
        if ig_username:
            login_err = None
            if _load_cookies(context, ig_username):
                page.goto('https://www.instagram.com/', timeout=15000, wait_until='domcontentloaded')
                page.wait_for_timeout(2000)
                if 'login' in page.url.lower():
                    login_err = _login(context, page, ig_username, ig_password)
            else:
                login_err = _login(context, page, ig_username, ig_password)

        if login_err:
            browser.close()
            return [], login_err

        try:
            url = f'https://www.instagram.com/{username}/'
            page.goto(url, timeout=45000, wait_until='domcontentloaded')
            page.wait_for_timeout(5000)

            bio = ''
            try:
                bio_el = page.query_selector('span')
                if bio_el:
                    bio = bio_el.inner_text()[:300]
            except:
                pass

            page.evaluate('window.scrollTo(0, 500)')
            page.wait_for_timeout(2000)

            links = page.query_selector_all('a[href*="/p/"]')
            seen = set()
            for link in links:
                if len(posts) >= max_posts:
                    break
                href = link.get_attribute('href') or ''
                if not href.startswith('/p/'):
                    continue
                post_url = f'https://www.instagram.com{href}'
                if post_url in seen:
                    continue
                seen.add(post_url)
                caption = ''
                img_url = ''
                try:
                    img = link.query_selector('img')
                    if img:
                        caption = img.get_attribute('alt') or ''
                        img_url = img.get_attribute('src') or ''
                except:
                    pass
                posts.append({
                    'Username': username,
                    'Bio': bio,
                    'Post URL': post_url,
                    'Caption': (caption or '')[:500],
                    'Image URL': img_url or '',
                })
        except Exception as e:
            browser.close()
            return posts, str(e)
        browser.close()

    msg = None if posts else 'Khong tim thay bai viet nao.'
    return posts, msg
