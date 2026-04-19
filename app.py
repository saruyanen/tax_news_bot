import os
import feedparser
import requests
from flask import Flask, jsonify
from datetime import datetime, timezone, timedelta
from googleapiclient.discovery import build

app = Flask(__name__)

# ── 環境変数 ──────────────────────────────────────────
LINE_TOKEN   = os.environ.get("LINE_TOKEN")
LINE_USER_ID = os.environ.get("LINE_USER_ID")
YOUTUBE_API_KEY = os.environ.get("YOUTUBE_API_KEY")

JST = timezone(timedelta(hours=9))

# ── RSSフィード一覧 ───────────────────────────────────
RSS_FEEDS = [
    # NHK
    {"url": "https://www3.nhk.or.jp/rss/news/cat6.xml",  "source": "NHK経済"},
    # 日本経済新聞
    {"url": "https://www.nikkei.com/rss/sns/nikkei.rss", "source": "日経新聞"},
    # 東洋経済オンライン
    {"url": "https://toyokeizai.net/list/feed/rss",       "source": "東洋経済"},
    # ダイヤモンド・オンライン
    {"url": "https://diamond.jp/feed/rss.rss",            "source": "ダイヤモンド"},
    # ITmedia ビジネスオンライン
    {"url": "https://rss.itmedia.co.jp/rss/2.0/bizid.xml","source": "ITmediaビジネス"},
    # 朝日新聞 経済
    {"url": "https://www.asahi.com/rss/asahi/business.rdf","source": "朝日新聞経済"},
    # 国税庁新着情報
    {"url": "https://www.nta.go.jp/information/release/rss.xml", "source": "国税庁"},
]

# ── キーワードフィルター ──────────────────────────────
KEYWORDS = [
    "税金", "節税", "脱税", "確定申告", "法人税", "消費税", "所得税",
    "税務調査", "追徴課税", "税率", "インボイス", "控除",
    "経営", "経理", "会計", "決算", "資金調達", "融資", "補助金",
    "助成金", "倒産", "破産", "M&A", "起業", "ベンチャー",
    "売上", "利益", "赤字", "黒字", "株価", "投資", "財務",
]

# YouTubeキーワード
YOUTUBE_KEYWORDS = [
    "節税", "税金対策", "確定申告", "法人税", "経営者", "起業",
    "資金調達", "会計", "経理", "インボイス", "脱税", "税務調査",
]

# タグマッピング
TAG_MAP = {
    "脱税": "【脱税】", "税務調査": "【税務調査】", "追徴": "【追徴課税】",
    "逮捕": "【逮捕】", "起訴": "【起訴】", "摘発": "【摘発】",
    "倒産": "【倒産】", "破産": "【破産】", "速報": "【速報】",
    "確定申告": "【確定申告】", "インボイス": "【インボイス】",
    "補助金": "【補助金】", "助成金": "【助成金】",
    "M&A": "【M&A】", "起業": "【起業】",
}

HASHTAGS = "#税金 #節税 #経営 #確定申告 #ビジネス #会計 #脱税 #インボイス"

# ── LINE送信 ──────────────────────────────────────────
def send_line(message: str):
    headers = {
        "Authorization": f"Bearer {LINE_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "to": LINE_USER_ID,
        "messages": [{"type": "text", "text": message}],
    }
    r = requests.post(
        "https://api.line.me/v2/bot/message/push",
        headers=headers,
        json=payload,
        timeout=10,
    )
    return r.status_code

# ── キーワード判定 ────────────────────────────────────
def matches_keyword(text: str) -> bool:
    return any(kw in text for kw in KEYWORDS)

def get_tag(text: str) -> str:
    for kw, tag in TAG_MAP.items():
        if kw in text:
            return tag
    return "【ビジネス】"

def make_summary(text: str, max_len: int = 60) -> str:
    """descriptionから要約を生成（タグ除去・文字数制限）"""
    import re
    clean = re.sub(r"<[^>]+>", "", text or "")
    clean = clean.strip().replace("\n", " ")
    return clean[:max_len] + "…" if len(clean) > max_len else clean

# ── RSS収集 ──────────────────────────────────────────
def fetch_rss_news() -> list:
    results = []
    seen_urls = set()

    for feed_info in RSS_FEEDS:
        try:
            feed = feedparser.parse(feed_info["url"])
        except Exception:
            continue

        for entry in feed.entries[:10]:
            title = entry.get("title", "")
            link  = entry.get("link", "")
            desc  = entry.get("summary", entry.get("description", ""))

            if link in seen_urls:
                continue
            if not matches_keyword(title + desc):
                continue

            seen_urls.add(link)

            # 公開時間
            if hasattr(entry, "published_parsed") and entry.published_parsed:
                pub_dt = datetime(*entry.published_parsed[:6], tzinfo=timezone.utc).astimezone(JST)
                pub_str = pub_dt.strftime("%Y/%m/%d %H:%M")
            else:
                pub_str = datetime.now(JST).strftime("%Y/%m/%d %H:%M")

            tag     = get_tag(title + desc)
            summary = make_summary(desc)

            msg = (
                f"{tag}【{feed_info['source']}】\n"
                f"{title}\n\n"
                f"{summary}\n\n"
                f"{HASHTAGS}\n"
                f"{link}\n"
                f"📅 {pub_str}"
            )
            results.append(msg)

    return results

# ── YouTube急上昇取得 ─────────────────────────────────
def fetch_youtube_trending() -> list:
    if not YOUTUBE_API_KEY:
        return []

    results = []
    try:
        youtube = build("youtube", "v3", developerKey=YOUTUBE_API_KEY)

        # 急上昇動画（日本・カテゴリ25=ニュース、カテゴリなしで幅広く取得）
        response = youtube.videos().list(
            part="snippet",
            chart="mostPopular",
            regionCode="JP",
            maxResults=20,
            hl="ja",
        ).execute()

        for item in response.get("items", []):
            snippet = item["snippet"]
            title   = snippet.get("title", "")
            vid_id  = item["id"]
            url     = f"https://www.youtube.com/watch?v={vid_id}"
            thumb   = snippet.get("thumbnails", {}).get("medium", {}).get("url", "")
            channel = snippet.get("channelTitle", "")

            # ビジネス・税金キーワードチェック
            if not any(kw in title for kw in YOUTUBE_KEYWORDS):
                continue

            pub_str = datetime.now(JST).strftime("%Y/%m/%d %H:%M")

            msg = (
                f"🎬【YouTube急上昇】\n"
                f"「{title}」\n"
                f"チャンネル: {channel}\n\n"
                f"▶️ {url}\n"
                f"🖼 {thumb}\n"
                f"📅 {pub_str}"
            )
            results.append(msg)

    except Exception as e:
        print(f"YouTube API error: {e}")

    return results

# ── メイン実行エンドポイント ──────────────────────────
@app.route("/run", methods=["GET"])
def run_bot():
    sent_count = 0

    # RSSニュース
    news_list = fetch_rss_news()
    for msg in news_list:
        status = send_line(msg)
        if status == 200:
            sent_count += 1

    # YouTube
    yt_list = fetch_youtube_trending()
    for msg in yt_list:
        status = send_line(msg)
        if status == 200:
            sent_count += 1

    total = len(news_list) + len(yt_list)
    return jsonify({
        "status": "ok",
        "total_found": total,
        "sent": sent_count,
        "timestamp": datetime.now(JST).strftime("%Y/%m/%d %H:%M"),
    })

@app.route("/", methods=["GET"])
def index():
    return jsonify({"status": "tax-news-bot running"})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
