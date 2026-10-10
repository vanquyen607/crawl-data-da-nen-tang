import json, time
from playwright.sync_api import sync_playwright
from playwright_stealth import stealth_sync, StealthConfig

def scrape_hashtag(hashtag, max_videos=100):
    data = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=[
            '--no-sandbox', '--disable-blink-features=AutomationControlled',
        ])
        context = browser.new_context(
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36',
            viewport={'width': 1280, 'height': 720},
            locale='en-US',
        )
        page = context.new_page()
        stealth_sync(page, StealthConfig(
            navigator_languages=False, navigator_vendor=False, navigator_user_agent=False,
        ))

        print(f'[TikTok] Dang truy cap TikTok...')
        page.goto('https://www.tiktok.com/search/user?q=tiktok', timeout=30000)
        page.wait_for_timeout(3000)

        print(f'[TikTok] Dang tim video co hashtag #{hashtag}...')
        offset = 0
        all_users = []
        seen = set()

        while len(all_users) < max_videos:
            result = page.evaluate(f'''
                async () => {{
                    const baseParams = {{
                        aid: '1988',
                        app_language: 'en',
                        app_name: 'tiktok_web',
                        keyword: '{hashtag}',
                        offset: '{offset}',
                        count: '100',
                        device_platform: 'web_pc',
                        cookie_enabled: 'true',
                        screen_width: '1280',
                        screen_height: '720',
                        region: 'VN',
                        user_is_login: 'false',
                        from_page: 'search',
                    }};

                    const resp = await fetch('https://www.tiktok.com/api/search/general/full/?' + new URLSearchParams(baseParams).toString(), {{
                        headers: {{'Referer': 'https://www.tiktok.com/search/user?q={hashtag}'}}
                    }});
                    if (!resp.ok) return JSON.stringify({{users: [], hasMore: false}});
                    const json = await resp.json();

                    const users = [];
                    const seen_local = new Set();
                    let hasMore = json.has_more || false;

                    if (json.data && Array.isArray(json.data)) {{
                        for (const entry of json.data) {{
                            if (entry.type === 1 && entry.item) {{
                                const author = entry.item.author || {{}};
                                const id = author.uniqueId;
                                if (id && !seen_local.has(id)) {{
                                    seen_local.add(id);
                                    users.push({{
                                        username: id,
                                        profileUrl: 'https://www.tiktok.com/@' + id,
                                    }});
                                }}
                            }}
                        }}
                    }}
                    return JSON.stringify({{users, hasMore}});
                }}
            ''')

            batch = json.loads(result) if result else {{'users': [], 'hasMore': False}}

            for u in batch.get('users', []):
                if u['username'] not in seen:
                    seen.add(u['username'])
                    all_users.append(u)

            print(f'[TikTok] Da tim thay {len(all_users)} nguoi dung')
            offset += 50

            if not batch.get('hasMore') or len(batch.get('users', [])) == 0:
                break
            page.wait_for_timeout(1000)

        users = all_users[:max_videos]
        print(f'[TikTok] Da tim thay {len(users)} nguoi dung tu video co hashtag #{hashtag}')

        for i, u in enumerate(users[:max_videos]):
            data.append({
                'Username': u['username'],
                'Profile URL': u['profileUrl'],
            })

        browser.close()
    return data
