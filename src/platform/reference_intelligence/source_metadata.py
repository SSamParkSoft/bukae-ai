"""Bounded provider snapshots, isolated from analysis prompts and media credentials."""
from __future__ import annotations

import json
from datetime import datetime, timezone

SCHEMA_VERSION = "reference-source-metadata.v1"
_METRICS = ("viewCount", "likeCount", "commentCount", "shareCount", "saveCount")
MAX_SNAPSHOT_BYTES = 128 * 1024
_TRUNCATED_FIELDS = ("title", "caption", "description", "comments", "hashtags", "author.id", "author.username", "author.displayName")
_TEXT_LIMITS = {"title": 1000, "caption": 20000, "description": 20000}
_VIEW_SOURCES = ("playCount", "videoPlayCount", "videoViewCount", "statistics.viewCount")


def _count(value: object) -> int | None:
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        significant = value.lstrip("0") or "0"
        if len(significant) > 19:
            return None
        value = int(significant)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not 0 <= value <= 2**63 - 1 or int(value) != value:
        return None
    return int(value)


def _text_fields(raw: dict, limits: dict, truncated: list[str] | None = None) -> dict:
    result = {}
    for key, limit in limits.items():
        value = raw.get(key)
        if isinstance(value, str):
            bounded = value[:limit]
            # JSONB cannot store NUL; malformed optional text must not break persistence.
            if "\x00" in bounded:
                continue
            try:
                bounded.encode("utf-8")
            except UnicodeEncodeError:
                continue
            result[key] = bounded
            if truncated is not None and len(value) > limit:
                truncated.append(key)
    return result


def _utc_timestamp(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 100:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return None
        return parsed.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError):
        return None


def normalize_source_metadata(value: object) -> dict | None:
    """Whitelist optional snapshots; malformed metadata never invalidates core analysis."""
    if not isinstance(value, dict) or value.get("schemaVersion") != SCHEMA_VERSION:
        return None
    collected_at = _utc_timestamp(value.get("collectedAt"))
    if collected_at is None:
        return None
    result = {"schemaVersion": SCHEMA_VERSION, "collectedAt": collected_at}
    for key in _METRICS:
        count = _count(value.get(key))
        if count is not None:
            result[key] = count
    if value.get("viewCountSource") in _VIEW_SOURCES and "viewCount" in result:
        result["viewCountSource"] = value["viewCountSource"]
    truncated = []
    result.update(_text_fields(value, _TEXT_LIMITS, truncated))
    # Preserve earlier truncation on cache round trips; never invent new collection time.
    previous = value.get("truncatedFields")
    if isinstance(previous, list):
        truncated = list(dict.fromkeys(truncated + [key for key in previous if isinstance(key, str) and key in _TRUNCATED_FIELDS]))
    if truncated:
        result["truncatedFields"] = truncated
    published_at = _utc_timestamp(value.get("publishedAt"))
    if published_at is not None:
        result["publishedAt"] = published_at
    author = value.get("author")
    if isinstance(author, dict):
        author_truncated = []
        author = _text_fields(author, {"id": 500, "username": 500, "displayName": 500}, author_truncated)
        truncated.extend("author." + key for key in author_truncated)
        if author:
            result["author"] = author
    hashtags = value.get("hashtags")
    if isinstance(hashtags, list):
        if len(hashtags) > 50 or any(isinstance(tag, str) and len(tag) > 200 for tag in hashtags[:50]):
            truncated.append("hashtags")
        result["hashtags"] = [field["tag"] for tag in hashtags[:50] if (field := _text_fields({"tag": tag}, {"tag": 200}))]
    comments = value.get("comments")
    if isinstance(comments, dict) and comments.get("selection") in ("LATEST", "PROVIDER_ORDER") and isinstance(comments.get("items"), list):
        items = []
        if len(comments["items"]) > 10:
            truncated.append("comments")
        for raw in comments["items"][:10]:
            if not isinstance(raw, dict) or not isinstance(raw.get("text"), str):
                continue
            comment_truncated = []
            item = _text_fields(raw, {"id": 500, "text": 2000, "authorUsername": 500}, comment_truncated)
            if comment_truncated:
                truncated.append("comments")
            if "text" not in item:
                continue
            if len(raw["text"]) > 2000 or raw.get("textTruncated") is True:
                item["textTruncated"] = True
            for key in ("likeCount", "replyCount"):
                count = _count(raw.get(key))
                if count is not None:
                    item[key] = count
            published_at = _utc_timestamp(raw.get("publishedAt"))
            if published_at is not None:
                item["publishedAt"] = published_at
            items.append(item)
        result["comments"] = {"selection": comments["selection"], "limit": 10, "returnedCount": len(items), "items": items}
    if truncated:
        result["truncatedFields"] = list(dict.fromkeys(truncated))
    return bound_source_metadata(result)


def bound_source_metadata(value: dict, max_bytes: int = MAX_SNAPSHOT_BYTES) -> dict | None:
    """Drop optional heavy sections in wire order while preserving the metric snapshot."""
    result = dict(value)
    truncated = list(result.get("truncatedFields", []))
    for field in ("comments", "description", "caption", "hashtags"):
        if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= max_bytes:
            return result
        if field in result:
            del result[field]
            if field not in truncated:
                truncated.append(field)
            result["truncatedFields"] = list(truncated)
    if len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= max_bytes:
        return result
    return None


def collect_source_metadata(platform: str, item: dict, *, collected_at: str | None = None) -> dict:
    """Capture only fields already supplied by this provider response; never fetch extras."""
    value = {"schemaVersion": SCHEMA_VERSION, "collectedAt": collected_at or datetime.now(timezone.utc).isoformat()}
    if platform == "TIKTOK":
        mapping = dict(zip(_METRICS, ("playCount", "diggCount", "commentCount", "shareCount", "collectCount")))
        value.update({key: item.get(field) for key, field in mapping.items()})
        value.update(viewCountSource="playCount", caption=item.get("text"), publishedAt=item.get("createTimeISO"))
        author = item.get("authorMeta")
        if isinstance(author, dict):
            value["author"] = {"id": author.get("id"), "username": author.get("name"), "displayName": author.get("nickName")}
        tags = item.get("hashtags")
        if isinstance(tags, list):
            value["hashtags"] = [tag.get("name") if isinstance(tag, dict) else tag for tag in tags]
        comments = item.get("comments")
        selection = "PROVIDER_ORDER"
    elif platform == "INSTAGRAM":
        view_field = "videoPlayCount" if item.get("videoPlayCount") is not None else "videoViewCount"
        value.update(viewCount=item.get(view_field), viewCountSource=view_field, likeCount=item.get("likesCount"),
                     commentCount=item.get("commentsCount"), caption=item.get("caption"), publishedAt=item.get("timestamp"),
                     author={"id": item.get("ownerId"), "username": item.get("ownerUsername"), "displayName": item.get("ownerFullName")})
        if isinstance(item.get("hashtags"), list):
            value["hashtags"] = item["hashtags"]
        comments, selection = item.get("latestComments"), "LATEST"
    elif platform == "YOUTUBE":
        snippet = item.get("snippet") if isinstance(item.get("snippet"), dict) else {}
        statistics = item.get("statistics") if isinstance(item.get("statistics"), dict) else {}
        value.update({key: statistics.get(key) for key in ("viewCount", "likeCount", "commentCount")})
        value.update(viewCountSource="statistics.viewCount", title=snippet.get("title"), description=snippet.get("description"),
                     publishedAt=snippet.get("publishedAt"), author={"id": snippet.get("channelId"), "displayName": snippet.get("channelTitle")})
        comments, selection = None, "PROVIDER_ORDER"
    else:
        comments, selection = None, "PROVIDER_ORDER"
    if isinstance(comments, list):
        if len(comments) > 10:
            value["truncatedFields"] = ["comments"]
        mapped = []
        for comment in comments[:10]:
            if not isinstance(comment, dict):
                continue
            mapped.append({"id": comment.get("id"), "text": comment.get("text"),
                           "likeCount": comment.get("likesCount"), "replyCount": comment.get("repliesCount"),
                           "publishedAt": comment.get("timestamp"), "authorUsername": comment.get("ownerUsername")})
        value["comments"] = {"selection": selection, "items": mapped}
    return normalize_source_metadata(value)
