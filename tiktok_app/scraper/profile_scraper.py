import pandas as pd
import time
from playwright.sync_api import sync_playwright
from playwright_stealth import stealth_sync, StealthConfig

def scrape_profiles(input_file, output_file):
    df = pd.read_csv(input_file)
    updated_rows = []

    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-sandbox",
        "--disable-setuid-sandbox",
        "--disable-dev-shm-usage",
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=launch_args)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            viewport={"width": 1280, "height": 720},
            locale="en-US",
        )
        page = context.new_page()

        stealth_config = StealthConfig(
            navigator_languages=False,
            navigator_vendor=False,
            navigator_user_agent=False,
        )
        stealth_sync(page, stealth_config)

        for index, row in df.iterrows():
            url = row.get("Profile URL")
            if not url:
                continue

            for col in ["Following", "Followers", "Likes", "Bio"]:
                if col not in row or pd.isna(row[col]) or row[col] == "":
                    row[col] = ""

            if row.get("Followers") != "":
                updated_rows.append(row)
                continue

            try:
                print(f"[TikTok Profile] Dang cao: {url}")
                page.goto(url, timeout=60000)
                page.wait_for_timeout(5000)

                followers = ""
                following = ""
                likes = ""
                bio = ""

                selectors = {
                    "followers": '[data-e2e="followers-count"]',
                    "following": '[data-e2e="following-count"]',
                    "likes": '[data-e2e="likes-count"]',
                    "bio": '[data-e2e="user-bio"]',
                }

                for key, sel in selectors.items():
                    try:
                        el = page.query_selector(sel)
                        if el:
                            val = el.inner_text().strip()
                            if key == "followers":
                                followers = val
                            elif key == "following":
                                following = val
                            elif key == "likes":
                                likes = val
                            elif key == "bio":
                                bio = val
                    except:
                        pass

                if not followers:
                    for sel in ["strong[title*='Follower']", "span[data-e2e='followers']", "strong:has-text('Follower')"]:
                        try:
                            el = page.query_selector(sel)
                            if el:
                                followers = el.inner_text().strip()
                                break
                        except:
                            continue

                row["Followers"] = followers
                row["Following"] = following
                row["Likes"] = likes
                row["Bio"] = bio
                print(f"[TikTok Profile] OK: Followers={followers}, Likes={likes}")

            except Exception as e:
                print(f"[TikTok Profile] Loi {url}: {e}")
                row["Followers"] = row["Following"] = row["Likes"] = row["Bio"] = ""

            updated_rows.append(row)

        browser.close()

    pd.DataFrame(updated_rows).to_csv(output_file, index=False, encoding="utf-8-sig")
