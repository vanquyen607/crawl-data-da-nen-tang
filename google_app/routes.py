from flask import Blueprint, render_template, request, send_from_directory, send_file, after_this_request
import os, time, re, random
import pandas as pd
import httpx
from bs4 import BeautifulSoup
from urllib.parse import quote_plus, unquote
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOWNLOAD_DIR = os.path.join(BASE_DIR, 'static', 'downloads')

google_blueprint = Blueprint('google', __name__,
                             template_folder='templates',
                             static_folder='static')

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
]


def _extract_real_url(google_url):
    if google_url.startswith("/url?q="):
        q = unquote(google_url[7:])
        return q.split("&")[0]
    return google_url


def scrape_google_search(keyword, num_results=30):
    results = []
    seen_links = set()
    start = 0

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            "--disable-blink-features=AutomationControlled",
            "--no-sandbox",
        ])
        context = browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            locale="vi-VN",
            viewport={"width": 1280, "height": 800},
        )
        page = context.new_page()

        while len(results) < num_results:
            url = f"https://www.google.com/search?q={quote_plus(keyword)}&start={start}"
            print(f"[GG] Dang truy cap: {url}")

            try:
                page.goto(url, timeout=30000, wait_until="networkidle")
                page.wait_for_timeout(2000)

                if "sorry" in page.url.lower():
                    print("[GG] Google chan (captcha), dung lai.")
                    break

                items = page.query_selector_all("div.g, div[data-hveid]")
                if not items:
                    items = page.query_selector_all("div#search div[role='heading']")
                if not items:
                    items = page.query_selector_all("h3")

                if not items:
                    print("[GG] Khong tim thay ket qua nao.")
                    break

                print(f"[GG] Tim thay {len(items)} ket qua tren trang {start//10 + 1}")
                new_count = 0

                for item in items:
                    if len(results) >= num_results:
                        break

                    try:
                        link_el = item.query_selector("a[href^='http'], a[href^='/url']")
                        if not link_el:
                            link_el = item.query_selector("a")
                        if not link_el:
                            continue

                        href = link_el.get_attribute("href") or ""
                        link = _extract_real_url(href)
                        if not link.startswith("http") or "google.com" in link:
                            continue

                        title_el = item.query_selector("h3") or item.query_selector("[role='heading']")
                        title = title_el.inner_text().strip() if title_el else ""

                        if not title:
                            continue
                        if link in seen_links:
                            continue
                        seen_links.add(link)

                        display_link = re.sub(r"^https?://", "", link).split("/")[0]
                        snippet = ""

                        results.append({
                            "title": title,
                            "link": link,
                            "displayLink": display_link,
                            "snippet": snippet,
                        })
                        new_count += 1
                    except Exception:
                        continue

                print(f"  -> Lay duoc {new_count} ket qua moi")
                if new_count == 0:
                    break

                start += 10
                page.wait_for_timeout(random.randint(2000, 4000))

            except PlaywrightTimeout:
                print("[GG] Timeout, thu lai...")
                continue
            except Exception as e:
                print(f"[GG] Loi: {e}")
                break

        browser.close()

    return results[:num_results]


def clean_phone(phone):
    try:
        phone = str(int(phone)) if isinstance(phone, (int, float)) else str(phone)
        digits = ''.join(re.findall(r'\d+', phone))
        if len(digits) < 9 or len(digits) > 15:
            return ''
        if digits.startswith('0084'):
            digits = '0' + digits[4:]
        elif digits.startswith('84'):
            digits = '0' + digits[2:]
        return "'" + digits
    except:
        return ''


@google_blueprint.route('/', methods=['GET', 'POST'])
def index():
    elapsed_time = None
    record_count = 0
    generated_files = []
    error = None
    download_filename = None

    if request.method == 'POST':
        start_time = time.time()
        keywords = []

        query = request.form.get('query')
        if query:
            keywords.append(query.strip())

        if 'file' in request.files:
            uploaded_file = request.files['file']
            if uploaded_file.filename != '':
                try:
                    ext = os.path.splitext(uploaded_file.filename)[-1].lower()
                    if ext == '.csv':
                        df_file = pd.read_csv(uploaded_file, header=None)
                    elif ext in ['.xls', '.xlsx']:
                        df_file = pd.read_excel(uploaded_file, header=None)
                    else:
                        return render_template('google.html', error='Chỉ hỗ trợ file .csv, .xls, .xlsx')

                    file_keywords = df_file.iloc[:, 0].dropna().astype(str).apply(str.strip)
                    keywords += [kw for kw in file_keywords if kw]
                except Exception as e:
                    return render_template('google.html', error=f'Lỗi đọc file: {e}')

        if not keywords:
            return render_template('google.html', error='Không có từ khóa nào để tìm kiếm.')

        os.makedirs(DOWNLOAD_DIR, exist_ok=True)

        for keyword in keywords:
            safe_keyword = keyword.replace(" ", "_")
            filename = f'google_{safe_keyword}.xlsx'
            filepath = os.path.join(DOWNLOAD_DIR, filename)

            if os.path.exists(filepath):
                old_df = pd.read_excel(filepath)
                already_titles = set(old_df['Tiêu đề'].dropna().unique())
            else:
                old_df = pd.DataFrame()
                already_titles = set()

            search_results = scrape_google_search(keyword, num_results=30)
            time.sleep(random.uniform(1, 2))

            if not search_results:
                error = f'Không tìm thấy kết quả cho từ khóa "{keyword}"'
                continue

            df_new = pd.DataFrame(search_results)
            df_new.rename(columns={
                'title': 'Tiêu đề',
                'link': 'Đường dẫn',
                'snippet': 'Mô tả',
                'displayLink': 'Domain',
            }, inplace=True)

            if 'Domain' in df_new.columns:
                df_new.drop(columns=['Domain'], inplace=True)

            df_new.drop_duplicates(subset='Tiêu đề', inplace=True)
            df_new = df_new[~df_new['Tiêu đề'].isin(already_titles)]

            df = pd.concat([old_df, df_new], ignore_index=True)

            for col in ['Địa chỉ', 'Điện thoại', 'Email']:
                if col not in df.columns:
                    df[col] = ''

            for i, row in df[df['Điện thoại'] == ''].iterrows():
                try:
                    url = row['Đường dẫn']
                    if not url.startswith('http'):
                        url = 'https://' + url
                    headers = {'User-Agent': random.choice(USER_AGENTS)}
                    resp = httpx.get(url, headers=headers, timeout=10, follow_redirects=True)
                    soup = BeautifulSoup(resp.text, 'html.parser')

                    text = soup.get_text(separator=' ', strip=True)
                    all_text = text + ' ' + ' '.join(str(t) for t in soup.find_all())

                    email_matches = re.findall(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', text)

                    phone_keywords = ['hotline', 'sđt', 'sdt', 'số điện thoại', 'liên hệ', 'tel', 'phone', 'call']
                    phone_lines = [line for line in soup.stripped_strings if any(k in line.lower() for k in phone_keywords)]
                    phone_related_text = ' '.join(phone_lines)
                    phone_matches = re.findall(r'(?:(?:\+84|0|0084)?(?:[\s\-.]?\d){8,10})', phone_related_text)
                    if not phone_matches:
                        phone_matches = re.findall(r'(?:(?:\+84|0|0084)?(?:[\s\-.]?\d){8,10})', all_text)
                    tel_links = re.findall(r'tel:(\+?\d{9,15})', all_text)
                    phone_matches += tel_links

                    cleaned_phones = list(dict.fromkeys([clean_phone(p) for p in phone_matches if clean_phone(p)]))

                    address = ''
                    for line in soup.stripped_strings:
                        if any(k in line.lower() for k in ['địa chỉ', 'address', 'đc']):
                            address = line
                            break
                    if not address:
                        addr_pattern = re.compile(r'\d+[\/\s]*[\w\s]*(?:phường|xã|quận|huyện|tp\.|thành phố|đường|street|road)', re.IGNORECASE)
                        addr_match = addr_pattern.search(text)
                        if addr_match:
                            address = addr_match.group(0).strip()

                    df.at[i, 'Email'] = email_matches[0] if email_matches else ''
                    df.at[i, 'Điện thoại'] = cleaned_phones[0] if cleaned_phones else ''
                    df.at[i, 'Địa chỉ'] = address.strip() if address else ''

                except Exception as e:
                    print(f"⚠️ Bỏ qua {row['Đường dẫn']}: {e}")
                    continue

            try:
                df.to_excel(filepath, index=False, engine='openpyxl')
            except Exception as ex:
                csv_filepath = filepath.replace('.xlsx', '.csv')
                df.to_csv(csv_filepath, index=False, encoding='utf-8-sig')
                filepath = csv_filepath
                filename = filename.replace('.xlsx', '.csv')
                print(f"⚠️ Khong the tao Excel, chuyen sang CSV: {ex}")

            if os.path.exists(filepath):
                record_count += len(df)
                generated_files.append(filename)
                error = None
            else:
                error = f'Loi tao file cho tu khoa "{keyword}"'

        elapsed_time = round(time.time() - start_time, 2)

        download_filename = generated_files[0] if generated_files and not error else None

    return render_template('google.html',
                           elapsed_time=elapsed_time,
                           record_count=record_count,
                           generated_files=generated_files,
                           error=error,
                           download_filename=download_filename)


@google_blueprint.route('/downloads/<filename>')
def download_file(filename):
    return send_from_directory('static/downloads', filename, as_attachment=True)
