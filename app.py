import os
import re
from datetime import datetime
from flask import Flask, render_template, request, jsonify
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

YOUTUBE_API_KEY = os.getenv("YOUTUBE_API_KEY", "")

# Keywords for filtering India/China related comments
INDIA_KEYWORDS = [
    "india", "indian", "bharat", "hindi", "hindustan", "modi", "delhi",
    "mumbai", "bangalore", "chennai", "kolkata", "नमस्ते", "भारत",
]
CHINA_KEYWORDS = [
    "china", "chinese", "beijing", "shanghai", "xi jinping", "ccp",
    "prc", "sino", "zhongguo", "中国", "北京", "上海", "习近平",
]
COMBINED_KEYWORDS = INDIA_KEYWORDS + CHINA_KEYWORDS

FILTER_PATTERNS = [re.compile(kw, re.IGNORECASE) for kw in COMBINED_KEYWORDS]


def is_relevant(text: str) -> bool:
    return any(p.search(text) for p in FILTER_PATTERNS)


def get_youtube_client():
    if not YOUTUBE_API_KEY:
        raise ValueError("YOUTUBE_API_KEY is not set")
    return build("youtube", "v3", developerKey=YOUTUBE_API_KEY)


def fetch_comments(video_id: str, max_results: int = 200) -> list[dict]:
    youtube = get_youtube_client()
    comments = []
    next_page_token = None

    while len(comments) < max_results:
        batch = min(100, max_results - len(comments))
        params = {
            "part": "snippet",
            "videoId": video_id,
            "maxResults": batch,
            "textFormat": "plainText",
            "order": "relevance",
        }
        if next_page_token:
            params["pageToken"] = next_page_token

        response = youtube.commentThreads().list(**params).execute()

        for item in response.get("items", []):
            snippet = item["snippet"]["topLevelComment"]["snippet"]
            comments.append({
                "id": item["id"],
                "author": snippet["authorDisplayName"],
                "text": snippet["textDisplay"],
                "likes": snippet["likeCount"],
                "published_at": snippet["publishedAt"],
                "reply_count": item["snippet"]["totalReplyCount"],
            })

        next_page_token = response.get("nextPageToken")
        if not next_page_token:
            break

    return comments


def search_videos(query: str, max_results: int = 10) -> list[dict]:
    youtube = get_youtube_client()
    response = youtube.search().list(
        part="snippet",
        q=query,
        type="video",
        maxResults=max_results,
        order="relevance",
    ).execute()

    videos = []
    for item in response.get("items", []):
        snippet = item["snippet"]
        videos.append({
            "id": item["id"]["videoId"],
            "title": snippet["title"],
            "channel": snippet["channelTitle"],
            "description": snippet["description"][:200],
            "published_at": snippet["publishedAt"],
            "thumbnail": snippet["thumbnails"]["medium"]["url"],
        })
    return videos


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/search-videos")
def api_search_videos():
    query = request.args.get("q", "india china relations")
    try:
        videos = search_videos(query, max_results=10)
        return jsonify({"videos": videos})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except HttpError as e:
        return jsonify({"error": f"YouTube API error: {e}"}), 502


@app.route("/api/comments")
def api_comments():
    video_id = request.args.get("video_id", "")
    filter_mode = request.args.get("filter", "relevant")  # "relevant" or "all"
    max_results = min(int(request.args.get("max", 200)), 500)

    if not video_id:
        return jsonify({"error": "video_id is required"}), 400

    try:
        comments = fetch_comments(video_id, max_results=max_results)

        if filter_mode == "relevant":
            filtered = [c for c in comments if is_relevant(c["text"])]
        else:
            filtered = comments

        # Tag each comment with detected regions
        for c in filtered:
            c["tags"] = []
            lower = c["text"].lower()
            if any(re.search(kw, lower) for kw in INDIA_KEYWORDS):
                c["tags"].append("india")
            if any(re.search(kw, lower) for kw in CHINA_KEYWORDS):
                c["tags"].append("china")

        return jsonify({
            "video_id": video_id,
            "total_fetched": len(comments),
            "total_filtered": len(filtered),
            "comments": filtered,
        })
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
    except HttpError as e:
        return jsonify({"error": f"YouTube API error: {e}"}), 502


if __name__ == "__main__":
    app.run(debug=True, port=5000)
