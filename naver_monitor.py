"""
네이버 스마트블록 모니터링 자동화
- keywords.txt에서 키워드를 읽어 네이버 검색
- 각 키워드의 스마트블록 제목 수집
- 결과를 Google Sheets에 날짜별 시트로 저장
"""
import re
import asyncio
import pickle
import os
from datetime import datetime
from playwright.async_api import async_playwright
import gspread
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

# ───────── 설정 (본인 환경에 맞게 수정) ─────────
KEYWORDS_PATH    = r"C:\Users\User\Desktop\예지\claude에게 먹일 파일\용가 검색 키워드.txt"
CREDENTIALS_PATH = r"C:\Users\User\Desktop\예지\claude에게 먹일 파일\google_credentials.json"
TOKEN_PATH       = r"C:\Users\User\Desktop\예지\claude에게 먹일 파일\token.pickle"
SPREADSHEET_NAME = "용가 네이버 스마트블록 모니터링"
MAX_ITEMS_PER_BLOCK = 10   # 스마트블록 당 최대 수집 게시글 수
# ─────────────────────────────────────────────

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

# 수집하지 않을 스마트블록 키워드
SKIP_BLOCK_KEYWORDS = [
    "플레이스", "검색결과 안내", "광고", "파워링크", "라운지",
    "새로 오픈했어요", "네이버 클립", "함께 보는", "숏텐츠",
]

JS_EXTRACT = """
function(maxItems) {
    var blocks = document.querySelectorAll('.api_subject_bx');
    var output = [];
    var skipKws = arguments[1];

    blocks.forEach(function(block) {
        var h2 = block.querySelector('h2.sds-comps-text');
        var blockName = h2 ? h2.innerText.trim() : '';
        if (!blockName) return;
        if (skipKws.some(function(kw) { return blockName.indexOf(kw) !== -1; })) return;

        var count = 0;
        var waitingForTitle = false;
        var allA = block.querySelectorAll('a');

        allA.forEach(function(a) {
            if (count >= maxItems) return;
            var cls = a.className || '';
            var text = a.innerText.trim();

            // 저자 링크 → 다음이 제목
            if (cls.indexOf('fender-ui_475445f0') !== -1) {
                waitingForTitle = true;
                return;
            }
            // 더보기 버튼 무시
            if (cls.indexOf('fender-ui_b50525cd') !== -1) return;

            // 저자 다음 첫 번째 유효 링크 = 게시글 제목
            if (waitingForTitle) {
                if (text.length >= 12 && text.length <= 100 &&
                    text.indexOf('http') !== 0 &&
                    !/^[0-9]+[.)]/.test(text)) {
                    output.push({ block: blockName, title: text, url: a.href || '' });
                    count++;
                    waitingForTitle = false;
                }
            }
        });
    });

    return output;
}
"""


def read_keywords(path: str) -> list[str]:
    keywords = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split("\t", 1)
            keyword = parts[1] if len(parts) == 2 else parts[0]
            keyword = re.sub(r"^\d+\s*", "", keyword).strip()
            if keyword:
                keywords.append(keyword)
    return keywords


def get_google_creds() -> Credentials:
    creds = None
    if os.path.exists(TOKEN_PATH):
        with open(TOKEN_PATH, "rb") as f:
            creds = pickle.load(f)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(CREDENTIALS_PATH, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_PATH, "wb") as f:
            pickle.dump(creds, f)
    return creds


def setup_google_sheets(name: str):
    gc = gspread.authorize(get_google_creds())
    try:
        return gc.open(name)
    except gspread.SpreadsheetNotFound:
        sh = gc.create(name)
        print(f"새 스프레드시트 생성: {name}")
        return sh


def get_or_create_worksheet(sh, title: str):
    try:
        ws = sh.worksheet(title)
        ws.clear()
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(title=title, rows=2000, cols=6)
    return ws


async def get_smart_blocks(page, keyword: str) -> list[dict]:
    url = f"https://search.naver.com/search.naver?query={keyword}"
    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_timeout(3000)

    for _ in range(10):
        await page.mouse.wheel(0, 800)
        await page.wait_for_timeout(300)

    return await page.evaluate(JS_EXTRACT, MAX_ITEMS_PER_BLOCK, SKIP_BLOCK_KEYWORDS)


async def main():
    print(f"[{datetime.now().strftime('%H:%M:%S')}] 시작")

    keywords = read_keywords(KEYWORDS_PATH)
    print(f"키워드 {len(keywords)}개 로드")

    sh = setup_google_sheets(SPREADSHEET_NAME)
    today = datetime.now().strftime("%Y-%m-%d")
    ws = get_or_create_worksheet(sh, today)
    ws.append_row(["검색 키워드", "스마트 블록", "게시글 제목", "링크", "수집 시간"])

    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    all_rows = []

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage"],
        )
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            locale="ko-KR",
        )
        page = await context.new_page()

        for i, keyword in enumerate(keywords, 1):
            print(f"  [{i}/{len(keywords)}] {keyword} 검색 중...")
            try:
                results = await get_smart_blocks(page, keyword)
                if results:
                    for r in results:
                        all_rows.append([keyword, r["block"], r["title"], r["url"], now_str])
                else:
                    all_rows.append([keyword, "스마트 블록 없음", "-", "-", now_str])
            except Exception as e:
                print(f"    오류: {e}")
                all_rows.append([keyword, "오류", str(e), "-", now_str])

            await asyncio.sleep(1.5)

        await browser.close()

    if all_rows:
        ws.append_rows(all_rows, value_input_option="RAW")

    print(f"[{datetime.now().strftime('%H:%M:%S')}] 완료 - {len(all_rows)}개 행 저장")
    print(f"시트: {SPREADSHEET_NAME} > {today}")


if __name__ == "__main__":
    asyncio.run(main())
