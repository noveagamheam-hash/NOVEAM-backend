"""Community projection of canonical personal and Company Page posts."""
from datetime import datetime, timezone


def page_post_for_community(post, attachment=None):
    photo = post.get("page_photo_file_id")
    return {**post, "source_type": "page", "feed_key": f"page:{post['id']}",
            "author_name": post["page_name"], "author_username": "",
            "author_photo": f"file:{photo}" if photo else "",
            "author_profile_url": f"/page-profile.html?id={post['page_id']}",
            "post_type": "PAGE", "category": post["page_type"], "visibility": "PUBLIC",
            "attachment": attachment, "is_owner": False}


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, TypeError, OverflowError):
        return 0


def merge_community_posts(personal, company, mode):
    users = [{**p, "source_type": "user", "feed_key": f"user:{p['id']}"} for p in personal]
    pages = sorted(company, key=lambda p: timestamp(p.get("created_at")), reverse=True)
    if mode == "chronological":
        combined = sorted(users + pages, key=lambda p: timestamp(p.get("created_at")), reverse=True)
    else:
        # Keep personal ranking order and interleave one Company update per three personal posts.
        combined = []
        for index in range(max(len(pages), (len(users) + 2) // 3)):
            if index < len(pages):
                combined.append(pages[index])
            combined.extend(users[index * 3:index * 3 + 3])
    seen = set()
    result = []
    for post in combined:
        if post["feed_key"] not in seen:
            seen.add(post["feed_key"])
            result.append(post)
    return result
