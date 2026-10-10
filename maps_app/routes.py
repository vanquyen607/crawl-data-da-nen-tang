import os
import re
from datetime import datetime
from urllib.parse import quote

import httpx
import pandas as pd
from bs4 import BeautifulSoup
from flask import render_template, request, send_from_directory
from playwright.sync_api import sync_playwright, TimeoutError as PwTimeout

from . import maps_blueprint

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

HEADLESS = os.getenv('MAPS_HEADLESS', 'true').lower() == 'true'

COLUMNS = [
    'Tên', 'Đánh giá', 'Lượt đánh giá', 'Địa chỉ', 'Điện thoại',
    'Email', 'Website', 'Danh mục', 'Giờ mở cửa', 'Mức giá', 'Mã Plus Code',
    'Link Google Maps',
]


def empty_row(name, href):
    return dict.fromkeys(COLUMNS, '') | {'Tên': name, 'Link Google Maps': href}


def _txt(page, sel, timeout=3000):
    try:
        return page.locator(sel).first.inner_text(timeout=timeout).strip()
    except Exception:
        return ''


def _attr(page, sel, a='aria-label', timeout=2000):
    try:
        loc = page.locator(sel).first
        loc.wait_for(state='visible', timeout=timeout)
        v = loc.get_attribute(a)
        return v.strip() if v else ''
    except Exception:
        return ''


def _click(page, sel, timeout=3000):
    try:
        loc = page.locator(sel).first
        loc.wait_for(state='visible', timeout=timeout)
        loc.click()
        return True
    except Exception:
        return False


def _dismiss_cookie(page):
    for btn in [
        'button[aria-label*="Accept all"]',
        'button[aria-label*="Chấp nhận"]',
        'button[aria-label*="Đồng ý"]',
        'button:has-text("Accept")',
        'button:has-text("Chấp nhận")',
    ]:
        if _click(page, btn, timeout=1500):
            page.wait_for_timeout(500)
            return True
    return False


def extract_place(page, name, href):
    data = empty_row(name, href)
    page.wait_for_timeout(500)

    data['Tên'] = _txt(page, 'h1') or name

    r = _attr(page, '[role="img"][aria-label*="sao"], [role="img"][aria-label*="star"]')
    if r:
        m = re.search(r'([\d,]+(?:[,.]\d+)?)', r)
        if m:
            data['Đánh giá'] = m.group(1) + ' sao'

    rev = _attr(page, '[aria-label*="đánh giá"]', a='aria-label')
    if rev:
        m = re.search(r'([\d.,]+)\s*(?:bài\s*đánh\s*giá|review)', rev, re.IGNORECASE)
        if m:
            data['Lượt đánh giá'] = m.group(1)

    a = _txt(page, '[data-item-id*="address"]')
    if a:
        a = re.sub(r'^[^\w]+', '', a).strip()
    data['Địa chỉ'] = a or ''

    p = _attr(page, 'button[data-item-id*="phone"], a[data-item-id*="phone"]')
    if p:
        data['Điện thoại'] = re.sub(r'[^\d+]', '', p)

    web = _attr(page, 'a[data-item-id*="website"], a[data-item-id*="authority"]', 'href')
    if not web:
        web = page.evaluate("""() => {
            for (const a of document.querySelectorAll('a')) {
                const t = (a.getAttribute('aria-label') || '').toLowerCase()
                if (t.includes('website') || t.includes('trang web')) return a.href || ''
            }
            return ''
        }""")
    data['Website'] = web

    email = ''
    email = _txt(page, '[data-item-id*="email"], a[href^="mailto:"]')
    if not email:
        email = page.evaluate("""() => {
            const text = document.body.innerText;
            const m = text.match(/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}/);
            return m ? m[0] : '';
        }""")
    if not email and web:
        try:
            resp = httpx.get(web, headers={
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'
            }, timeout=10, follow_redirects=True)
            soup = BeautifulSoup(resp.text, 'html.parser')
            text = soup.get_text(separator=' ', strip=True)
            matches = re.findall(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b', text)
            if matches:
                email = matches[0]
            if not email:
                obfuscated = re.findall(r'\b([A-Za-z0-9._%+-]+)\s*\[?at\]?\s*([A-Za-z0-9.-]+)\s*\[?dot\]?\s*([A-Za-z]{2,})\b', text, re.IGNORECASE)
                if obfuscated:
                    email = f'{obfuscated[0][0]}@{obfuscated[0][1]}.{obfuscated[0][2]}'
        except Exception:
            pass
    data['Email'] = email

    danh_muc = _txt(page, 'button[jsaction*="category"], a[href*="search?"]')
    data['Danh mục'] = danh_muc

    hours_btn = page.locator('button[aria-label*="giờ"]').first
    if hours_btn.count():
        aria = hours_btn.get_attribute('aria-label') or ''
        if aria and 'Sao chép giờ' in aria:
            parts = []
            for btn in page.locator('button[aria-label*="giờ"]').all():
                try:
                    a = btn.get_attribute('aria-label') or ''
                    if 'Sao chép giờ' in a:
                        day_hours = a.replace(', Sao chép giờ mở cửa', '').strip()
                        parts.append(day_hours)
                except:
                    pass
            if parts:
                data['Giờ mở cửa'] = ' | '.join(parts)

    if not data['Giờ mở cửa']:
        hours_parent = page.locator('text=Đang mở cửa').first
        if hours_parent.count():
            try:
                hours_parent.click(timeout=2000)
                page.wait_for_timeout(1000)
                days = page.locator('text=Thứ Hai, text=Thứ Ba, text=Thứ Tư, text=Thứ Năm, text=Thứ Sáu, text=Thứ Bảy, text=Chủ Nhật')
                day_lines = []
                for d in ['Thứ Hai', 'Thứ Ba', 'Thứ Tư', 'Thứ Năm', 'Thứ Sáu', 'Thứ Bảy', 'Chủ Nhật']:
                    el = page.locator(f'text={d}').first
                    if el.count():
                        parent = el.locator('xpath=..')
                        if parent.count():
                            day_lines.append(parent.first.inner_text().strip()[:40])
                if day_lines:
                    data['Giờ mở cửa'] = ' | '.join(day_lines)
                page.keyboard.press('Escape')
                page.wait_for_timeout(500)
            except Exception:
                pass

    price = page.evaluate("""() => {
        const lines = document.body.innerText.split('\\n');
        for (const line of lines) {
            const t = line.trim();
            if (/^[\\d.,]+\\s*-\\s*[\\d.,]+\\s*[₫$]/.test(t) && t.length < 25) return t;
        }
        return '';
    }""")
    if not price:
        price = _txt(page, 'button[data-item-id="0"]')
    data['Mức giá'] = price or ''

    plus = _txt(page, '[data-item-id="oloc"]')
    if plus:
        m = re.search(r'([A-Z0-9]{4,8}\+[A-Z0-9]{2,4})', plus)
        if m:
            data['Mã Plus Code'] = m.group(1)

    return data


def crawl_maps(page, keyword, max_results):
    search_url = f'https://www.google.com/maps/search/{quote(keyword)}/'

    page.goto(search_url, wait_until='commit', timeout=30000)
    page.wait_for_load_state('domcontentloaded', timeout=15000)
    _dismiss_cookie(page)

    try:
        page.locator('[role="feed"]').wait_for(state='visible', timeout=8000)
    except PwTimeout:
        pass
    page.wait_for_timeout(1000)

    if 'sorry' in page.url.lower():
        print('[MAPS] Google blocked')
        return []

    # Phase 1: collect all place links quickly
    links_seen = set()
    collected = []
    stale = 0

    while stale < 15 and (max_results <= 0 or len(collected) < max_results):
        links = page.locator('a[href*="/maps/place/"]')
        count = links.count()
        found = False

        for i in range(count):
            if max_results > 0 and len(collected) >= max_results:
                break
            try:
                link = links.nth(i)
                name = link.get_attribute('aria-label') or ''
                href = link.get_attribute('href') or ''
                if not name or len(name) < 3 or name in links_seen:
                    continue
                if not href or 'maps/place' not in href:
                    continue
                links_seen.add(name)
                if href.startswith('/'):
                    href = 'https://www.google.com' + href
                collected.append((name, href))
                found = True
            except Exception:
                continue

        if found:
            stale = 0
        else:
            stale += 1

        page.evaluate('document.querySelector(\'[role="feed"]\')?.scrollBy(0, 8000)')
        page.wait_for_timeout(800)

    print(f'[MAPS] Collected {len(collected)} places')

    # Phase 2: extract details from each place (sequential, fast)
    results = []
    for name, href in collected:
        print(f'[MAPS] ({len(results)+1}/{len(collected)}) {name[:40]}')
        page.goto(href, wait_until='commit', timeout=15000)
        page.wait_for_load_state('domcontentloaded', timeout=8000)
        data = extract_place(page, name, href)
        results.append(data)

    print(f'[MAPS] Done: {len(results)} results')
    return results


@maps_blueprint.route('/')
def index():
    return render_template('maps.html')


@maps_blueprint.route('/crawl', methods=['POST'])
def crawl_route():
    keyword = request.form.get('keyword', '').strip()
    max_results = int(request.form.get('max_results', 20))
    if not keyword:
        return 'Vui lòng nhập từ khóa', 400

    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=HEADLESS,
            args=['--no-sandbox', '--disable-blink-features=AutomationControlled']
        )
        context = browser.new_context(
            viewport={'width': 1920, 'height': 1080},
            locale='vi-VN',
            timezone_id='Asia/Ho_Chi_Minh',
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36',
        )
        page = context.new_page()
        page.add_init_script("Object.defineProperty(navigator, 'webdriver', { get: () => undefined })")

        # Block unnecessary resources (fonts, map tiles) for faster loading
        page.route('**/*.{woff,woff2,ttf,eot,svg}', lambda route: route.abort())
        page.route('**/maps/vt/**', lambda route: route.abort())

        try:
            results = crawl_maps(page, keyword, max_results)
        except Exception as e:
            print(f'[MAPS] Error: {e}')
            results = []
        finally:
            browser.close()

    if not results:
        return 'Không tìm thấy kết quả nào. Vui lòng kiểm tra từ khóa hoặc thử lại.', 404

    clean_keyword = re.sub(r'[\\/*?:"<>|]', '_', keyword)[:30]
    filename = f'maps_{clean_keyword}_{timestamp}.xlsx'
    filepath = os.path.join(DOWNLOAD_DIR, filename)

    df = pd.DataFrame(results, columns=COLUMNS)
    df.to_excel(filepath, index=False, engine='openpyxl')

    return send_from_directory(DOWNLOAD_DIR, filename, as_attachment=True, download_name=filename)
