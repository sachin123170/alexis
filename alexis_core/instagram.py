"""Instagram via official Instagram Graph API (own Business/Creator account).

Needs in ~/.config/alexis/alexis.env:
  IG_ACCESS_TOKEN=<long-lived token with instagram_content_publish + instagram_basic>
  IG_USER_ID=<Instagram Business/Creator user id>
  IG_GRAPH_VERSION=v21.0   (optional)
"""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request


class InstagramError(Exception):
    pass


def _cfg():
    token = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    user = os.environ.get("IG_USER_ID", "").strip()
    ver = os.environ.get("IG_GRAPH_VERSION", "v21.0").strip() or "v21.0"
    if not token or not user:
        raise InstagramError(
            "Instagram connect nahi hai. ~/.config/alexis/alexis.env me "
            "IG_ACCESS_TOKEN aur IG_USER_ID dalo."
        )
    return token, user, ver


def _request(method: str, url: str, params=None, data=None):
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    body = None
    headers = {}
    if data is not None:
        body = urllib.parse.urlencode(data).encode("utf-8")
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            msg = json.loads(raw).get("error", {}).get("message", raw[:200])
        except ValueError:
            msg = raw[:200]
        raise InstagramError(f"Instagram error: {msg}") from None
    except Exception as e:  # noqa: BLE001
        raise InstagramError(f"Instagram tak nahi pahunch paya: {e}") from None
    try:
        return json.loads(raw)
    except ValueError:
        raise InstagramError("Instagram ne galat jawab diya.") from None


def profile_stats() -> dict:
    token, user, ver = _cfg()
    return _request(
        "GET",
        f"https://graph.facebook.com/{ver}/{user}",
        params={
            "fields": "username,followers_count,follows_count,media_count",
            "access_token": token,
        },
    )


def recent_media(limit: int = 3) -> list:
    token, user, ver = _cfg()
    data = _request(
        "GET",
        f"https://graph.facebook.com/{ver}/{user}/media",
        params={
            "fields": "id,caption,media_type,permalink,like_count,comments_count,timestamp",
            "limit": str(max(1, min(int(limit), 10))),
            "access_token": token,
        },
    )
    return data.get("data", [])


def publish(media_url: str, caption: str = "", is_reel: bool = False) -> dict:
    """Publish a photo/reel from a PUBLIC http(s) media URL."""
    token, user, ver = _cfg()
    url = (media_url or "").strip()
    if not url.startswith("http://") and not url.startswith("https://"):
        raise InstagramError(
            "Public media link chahiye (https:// se shuru). "
            "Local file ko pehle public link banao, phir post karo."
        )
    base = f"https://graph.facebook.com/{ver}/{user}"
    params = {"caption": caption or "", "access_token": token}
    if is_reel:
        params.update({"media_type": "REELS", "video_url": url})
    else:
        params["image_url"] = url
    created = _request("POST", f"{base}/media", data=params)
    creation_id = created.get("id")
    if not creation_id:
        raise InstagramError("Instagram ne media container nahi banaya.")

    if is_reel:
        # Reels ko process hone me time lagta hai.
        for _ in range(10):
            st = _request(
                "GET",
                f"https://graph.facebook.com/{ver}/{creation_id}",
                params={"fields": "status_code", "access_token": token},
            )
            code = st.get("status_code")
            if code == "FINISHED":
                break
            if code == "ERROR":
                raise InstagramError("Reel process fail ho gaya.")
            time.sleep(3)
        else:
            raise InstagramError("Reel abhi ready nahi hua. Thodi der baad try karo.")

    published = _request(
        "POST", f"{base}/media_publish", data={"creation_id": creation_id, "access_token": token}
    )
    if not published.get("id"):
        raise InstagramError("Instagram post publish nahi hua.")
    return published
