"""ALEXIS brain: turns a Hinglish/English sentence into an action and a reply."""

import ast
import operator
import re
import subprocess
import time
import urllib.parse
from datetime import datetime

from . import config, instagram, storage, termux

WAKE_WORDS = ("alexis",)
WAKE_VARIANTS = (
    "alexis", "alexi", "alex", "alexa", "elexis", "aleksis",
    "अलेक्सिस", "एलेक्सिस", "अलेक्सीस",
)
_WAKE_STRIP_RE = re.compile(
    r"^(?:hey\s+|ok\s+)?(?:alexis|alexi|alexa|alex|elexis|aleksis|अलेक्सिस|एलेक्सिस|अलेक्सीस)(?:[,:\s]+|$)",
    flags=re.I,
)

APPS = {
    "instagram": "com.instagram.android",
    "insta": "com.instagram.android",
    "whatsapp": "com.whatsapp",
    "youtube": "com.google.android.youtube",
    "chrome": "com.android.chrome",
    "browser": "com.android.chrome",
    "gmail": "com.google.android.gm",
    "maps": "com.google.android.apps.maps",
    "map": "com.google.android.apps.maps",
    "camera": "com.android.camera2",
    "gallery": "com.google.android.apps.photos",
    "photos": "com.google.android.apps.photos",
    "spotify": "com.spotify.music",
    "telegram": "org.telegram.messenger",
    "facebook": "com.facebook.katana",
    "snapchat": "com.snapchat.android",
    "twitter": "com.twitter.android",
    "x": "com.twitter.android",
    "settings": "com.android.settings",
    "calculator": "com.google.android.calculator",
    "calendar": "com.google.android.calendar",
    "clock": "com.google.android.deskclock",
    "phone": "com.android.dialer",
    "messages": "com.google.android.apps.messaging",
    "sms": "com.google.android.apps.messaging",
    "play store": "com.android.vending",
}

HINGLISH_NUMBERS = {
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5,
    "panch": 5, "chhe": 6, "che": 6, "chhah": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "gyarah": 11, "barah": 12, "pandrah": 15, "bees": 20, "pachees": 25,
    "tees": 30, "chalis": 40, "pachas": 50, "saath": 60,
}

HELP_TEXT = (
    "Main ye kar sakta hoon: "
    "time aur date batao; battery batao; meri location batao; "
    "Rahul ko message bhejo ki main aa raha hoon; Rahul ko call karo; "
    "10 minute baad paani peena yaad dila; note banao aur notes dikhao; "
    "torch jalao ya band karo; volume badhao ya ghatao; "
    "Instagram kholo; instagram post https link | caption; "
    "instagram schedule 30 https link | caption; instagram insights; instagram recent; "
    "youtube pe gaana search karo; google karo mausam; "
    "clipboard me likho; notification bhejo; vibrate karo; update karo; "
    "aur jo command bolo wahi karo. Band karne ke liye bolo: so jao."
)

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.USub: operator.neg, ast.UAdd: operator.pos}


def norm(text: str) -> str:
    return " ".join(re.sub(r"[?!,;]+", " ", (text or "").lower()).split())


def strip_wake(text: str) -> str:
    return _WAKE_STRIP_RE.sub("", (text or "").strip())


def _eval_node(node):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("too big")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    raise ValueError("unsupported")


def safe_calc(expr: str):
    expr = expr.replace("×", "*").replace("÷", "/").replace("x", "*").replace("^", "**")
    expr = re.sub(r"[^0-9\.\+\-\*/%\(\)\s]", "", expr).strip()
    if not expr:
        return None
    tree = ast.parse(expr, mode="eval")
    return _eval_node(tree)


def _fmt_num(v):
    if isinstance(v, float):
        if abs(v - round(v)) < 1e-9:
            return str(int(round(v)))
        return str(round(v, 6))
    return str(v)


class Alexis:
    def __init__(self):
        self.pending = None
        self._contacts = None
        self._contacts_at = 0.0

    # ---------- public ----------

    def handle(self, raw: str):
        text = (raw or "").strip()
        if not text:
            return None
        text = _WAKE_STRIP_RE.sub("", text).strip()
        if not text:
            return None
        low = norm(text)
        if self.pending:
            return self._finish_pending(text, low)

        for fn in (
            self._try_instagram,
            self._try_sms,
            self._try_call,
            self._try_reminder,
            self._try_torch,
            self._try_volume,
            self._try_location,
            self._try_battery,
            self._try_note,
            self._try_clipboard,
            self._try_notification,
            self._try_vibrate,
            self._try_search,
            self._try_open,
            self._try_date_time,
            self._try_calc,
            self._try_update,
            self._try_help,
            self._try_custom,
        ):
            result = fn(text, low)
            if result is not None:
                return result
        return "Ye command samajh nahi aaya. Kya kar sakta hoon, ye sunne ke liye 'help' bolo."

    # ---------- pending (multi-turn) ----------

    def _finish_pending(self, text: str, low: str):
        p = self.pending
        self.pending = None
        if p.get("type") == "sms":
            if low in ("cancel", "nahi", "chhodo", "rehne do", "mat bhejo", "no"):
                return "Theek hai, SMS cancel."
            return self._send_sms(p["number"], p["display"], text)

    # ---------- contacts ----------

    def _get_contacts(self):
        now = time.time()
        if self._contacts is not None and now - self._contacts_at < 120:
            return self._contacts
        data, _ = termux.contacts()
        self._contacts = data or []
        self._contacts_at = now
        return self._contacts

    def _resolve(self, name_text: str):
        """Return (display_name, number) or None."""
        s = (name_text or "").strip()
        if not s:
            return None
        m = re.search(r"\+?\d[\d\s\-]{7,}", s)
        if m:
            digits = re.sub(r"\D", "", m.group(0))
            if len(digits) >= 8:
                plus = "+" if m.group(0).strip().startswith("+") else ""
                return (digits, plus + digits)
        for c in self._get_contacts():
            cname = str(c.get("name", "")).strip()
            cnum = str(c.get("number", "")).strip()
            if not cname or not cnum:
                continue
            if cname.lower() in s or s in cname.lower():
                return (cname, cnum)
        return None

    # ---------- SMS ----------

    def _try_sms(self, text: str, low: str):
        if not re.search(r"\b(sms|message|msg|sandesh|text)\b", low):
            return None
        if not re.search(r"\b(bhej\w*|send|karo|kar\s*do|likho|likh\s*do)\b", low):
            return None
        left, body = text, None
        for sep in (r"\bki\b", r"\bthat\b", ":"):
            m = re.search(sep, left, flags=re.I)
            if m:
                body = left[m.end():].strip()
                left = left[:m.start()]
                break
        clean = re.sub(
            r"\b(sms|message|msg|sandesh|text|bhejo|bhej\s*do|bhejdo|bhej|send|karo|kar\s*do|likho|likh\s*do|ko|par|pe|please)\b",
            " ",
            norm(left),
        )
        clean = " ".join(clean.split())
        target = self._resolve(clean)
        missing = f"{clean} contacts me nahi mila. Number bolo ya pehle contact save karo." if clean else None
        if body:
            if not target:
                return missing or "Kisko message bhejna hai? Naam ya number bolo. Jaise: Rahul ko message bhejo ki main aa raha hoon."
            return self._send_sms(target[1], target[0], body)
        if target:
            self.pending = {"type": "sms", "number": target[1], "display": target[0]}
            return "Message me kya likhna hai?"
        return missing or "Kisko message bhejna hai? Jaise: Rahul ko message bhejo ki main aa raha hoon."

    def _send_sms(self, number: str, display: str, body: str):
        ok, err = termux.sms_send(number, body)
        if ok:
            return f"SMS bhej diya {display} ko."
        return f"SMS nahi ja paya: {err}"

    # ---------- Call ----------

    def _try_call(self, text: str, low: str):
        if not re.search(r"\b(call|phone\s+karo|phone\s+lagao|phone\s+milao|dial)\b", low):
            return None
        clean = re.sub(
            r"\b(call|phone|karo|kar\s*do|lagao|milao|dial|ko|please)\b", " ", low
        )
        clean = " ".join(clean.split())
        target = self._resolve(clean)
        if not target:
            if clean:
                return f"{clean} contacts me nahi mila. Number bolo."
            return "Kisko call karna hai? Naam ya number bolo. Jaise: Rahul ko call karo."
        ok, err = termux.call(target[1])
        if ok:
            return f"{target[0]} ko call lag raha hai."
        return f"Call nahi lag paya: {err}"

    # ---------- Reminders / timers ----------

    def _try_reminder(self, text: str, low: str):
        is_timer = bool(re.search(r"\btimer\b", low))
        if not is_timer and not re.search(r"remind|yaad\s+dila|reminder", low):
            return None
        t = text.lower()
        has_when = bool(
            re.search(r"\d+\s*(second|sec|minute|min|hour|ghant[ae])", t)
            or re.search(r"\b(aadhe\s+ghante|aadha\s+ghanta|dedh\s+ghant[ae])\b", t)
        )
        if not is_timer and re.search(r"\b(list|dikhao|batao|sunao|kya\s+hai|pending|kitne\s+hai)\b", low) and not has_when:
            items = storage.load("reminders.json", [])
            if not isinstance(items, list) or not items:
                return "Koi reminder set nahi hai."
            parts = []
            for it in items[:5]:
                left = max(0, int(float(it.get("due", 0)) - time.time()))
                parts.append(f"{it.get('text', 'Reminder')} ({self._duration_label(left)} baad)")
            return "Aapke reminders: " + "; ".join(parts)
        if not is_timer and not has_when and re.search(r"\b(clear|saaf|hata\w*|delete)\b", low):
            storage.save("reminders.json", [])
            return "Saare reminders clear kar diye."
        seconds = None
        bhs = "|".join(sorted(HINGLISH_NUMBERS, key=len, reverse=True))
        m = re.search(
            r"\b(\d+|" + bhs + r")\s*(second|sec|seconds|minute|min|mins|minutes|मिनट|hour|hours|ghant[ae]|घंटे|घंटा)\b",
            t,
        )
        if m:
            word = m.group(1)
            value = int(word) if word.isdigit() else HINGLISH_NUMBERS[word]
            unit = m.group(2)
            if unit.startswith(("second", "sec")):
                seconds = value
            elif unit.startswith(("minute", "min", "मिनट")):
                seconds = value * 60
            else:
                seconds = value * 3600
        elif re.search(r"\baadhe\s+ghante\b|\baadha\s+ghanta\b", t):
            seconds = 30 * 60
        elif re.search(r"\bdedh\s+ghant[ae]\b", t):
            seconds = 90 * 60
        if not seconds or seconds <= 0:
            return "Kitne time baad yaad dilana hai? Jaise: 10 minute baad paani peena yaad dila."
        if seconds < 3:
            return "Kam se kam 3 second ka time bolo."

        if is_timer:
            task = "Timer"
        else:
            task = text
            if m:
                task = re.sub(re.escape(m.group(0)), " ", task, flags=re.I)
            task = re.sub(
                r"\baadhe\s+ghante\b|\baadha\s+ghanta\b|\bdedh\s+ghant[ae]\b", " ", task, flags=re.I
            )
            task = re.sub(
                r"\b(remind\s+me|remind\s+karo|remind\s+kar\s+do|remind|yaad\s+dila\s+do|yaad\s+dilana|yaad\s+dilao|yaad\s+dila|reminder|set\s+karo|kar\s+do|laga\s+do|lagao|please|baad|mein|me|in|par|pe)\b",
                " ",
                task,
                flags=re.I,
            )
            task = re.sub(r"\s+", " ", task).strip(" -:|")
            if not task:
                task = "Reminder"

        due = time.time() + seconds
        storage.add_item("reminders.json", {"text": task, "due": due})
        if is_timer:
            when = self._duration_label(seconds)
            return f"Theek hai, {when} baad timer bajega."
        when = self._duration_label(seconds)
        return f"Theek hai, {when} baad yaad dila dunga: {task}"

    @staticmethod
    def _duration_label(seconds: int) -> str:
        if seconds < 60:
            return f"{seconds} second"
        if seconds < 3600:
            m = seconds / 60
            return f"{_fmt_num(m)} minute"
        return f"{_fmt_num(round(seconds / 3600, 2))} ghante"

    # ---------- Torch ----------

    def _try_torch(self, text: str, low: str):
        if not re.search(r"\b(torch|flashlight|flash)\b", low):
            return None
        if re.search(r"\b(off|band|bujha\w*|hata\w*)\b", low):
            ok, err = termux.torch("off")
            return "Torch band." if ok else f"Torch band nahi ho paya: {err}"
        ok, err = termux.torch("on")
        return "Torch on." if ok else f"Torch on nahi ho paya: {err}"

    # ---------- Volume ----------

    def _try_volume(self, text: str, low: str):
        if not re.search(r"\b(volume|awaaz|sound)\b", low):
            return None
        m = re.search(r"\b(\d{1,2})\b", low)
        streams, err = termux.volume()
        current, maximum = None, 15
        if isinstance(streams, list):
            for s in streams:
                if s.get("stream") == "music":
                    try:
                        current = int(s.get("volume"))
                        maximum = int(s.get("max_volume", 15))
                    except (TypeError, ValueError):
                        pass
        if m:
            level = max(0, min(int(m.group(1)), maximum))
            ok, verr = termux.volume("music", level)
            return f"Volume {level} kar diya." if ok else f"Volume nahi badla: {verr}"
        if re.search(r"\b(mute|chup|silent|zero|band)\b", low):
            ok, verr = termux.volume("music", 0)
            return "Volume mute kar diya." if ok else f"Volume mute nahi hua: {verr}"
        if re.search(r"\b(badha\w*|up|tez|zyada|full|max)\b", low):
            base = current if current is not None else 7
            level = min(maximum, base + max(2, maximum // 4))
            ok, verr = termux.volume("music", level)
            return f"Volume {level} kar diya." if ok else f"Volume nahi badha: {verr}"
        if re.search(r"\b(ghata\w*|kam|down|dhima\w*)\b", low):
            base = current if current is not None else 7
            level = max(0, base - max(2, maximum // 4))
            ok, verr = termux.volume("music", level)
            return f"Volume {level} kar diya." if ok else f"Volume nahi ghata: {verr}"
        return f"Volume abhi {current if current is not None else 'pata nahi'} hai."

    # ---------- Location (own phone only) ----------

    def _try_location(self, text: str, low: str):
        if not re.search(r"\b(location|kahan\s+hoon|kahan\s+hu|meri\s+jagah|gps|locate\s+me)\b", low):
            return None
        loc, err = termux.location()
        if err or not loc:
            return f"Location nahi mili: {err}"
        lat = loc.get("latitude")
        lon = loc.get("longitude")
        acc = loc.get("accuracy")
        if lat is None or lon is None:
            return "Location nahi mili. GPS on karke dobara bolo."
        try:
            lat_s = f"{float(lat):.5f}"
            lon_s = f"{float(lon):.5f}"
            acc_s = f" Accuracy {int(float(acc))} meter." if acc is not None else ""
        except (TypeError, ValueError):
            lat_s, lon_s, acc_s = str(lat), str(lon), ""
        return f"Aapki location: latitude {lat_s}, longitude {lon_s}.{acc_s}"

    # ---------- Battery ----------

    def _try_battery(self, text: str, low: str):
        if not re.search(r"\b(battery|charge|charging)\b", low):
            return None
        d, err = termux.battery()
        if err or not d:
            return f"Battery status nahi mila: {err}"
        pct = d.get("percentage")
        status = d.get("status", "")
        temp = d.get("temperature")
        extra = ""
        if isinstance(temp, (int, float)):
            extra = f", temperature {round(temp, 1)} degree"
        return f"Battery {pct} percent hai, status {status}{extra}."

    # ---------- Notes ----------

    def _try_note(self, text: str, low: str):
        if re.search(r"\b(notes|note\s+(dikhao|sunao|batao|list|padho))\b", low):
            data = storage.load("notes.json", [])
            if not data:
                return "Koi note nahi hai."
            items = data[-10:]
            reply = "Aapke notes: " + "; ".join(f"{i + 1}) {n}" for i, n in enumerate(items))
            return reply
        if re.search(r"\bnote\s+(clear|delete|hata\w*|saaf)\b", low):
            storage.save("notes.json", [])
            return "Saare notes clear kar diye."
        m = re.match(r"^(?:ek\s+|mera\s+)?note\s+(?:banao|likho|lo|karo|me|mein|add\s+karo)\s*[:\-]?\s*(.+)$", text, flags=re.I)
        if m:
            content = m.group(1).strip()
            if not content:
                return "Note me kya likhna hai?"
            data = storage.load("notes.json", [])
            if not isinstance(data, list):
                data = []
            data.append(content)
            storage.save("notes.json", data[-100:])
            return f"Note save ho gaya: {content}"
        return None

    # ---------- Clipboard ----------

    def _try_clipboard(self, text: str, low: str):
        if "clipboard" not in low:
            return None
        m = re.search(r"clipboard\s+(?:me|mein|par|pe)\s+(?:likho|daalo|set\s+karo|rakho|copy\s+karo)\s*[:\-]?\s*(.+)$", text, flags=re.I)
        if m:
            content = m.group(1).strip()
            ok, err = termux.clipboard_set(content)
            return "Clipboard me daal diya." if ok else f"Clipboard me nahi daal paya: {err}"
        out, err = termux.clipboard_get()
        if err:
            return f"Clipboard nahi padh paya: {err}"
        return f"Clipboard me hai: {out}" if out else "Clipboard khali hai."

    # ---------- Notification ----------

    def _try_notification(self, text: str, low: str):
        m = re.search(r"notification\s+(?:bhejo|do|dikhao|lagao|karo)\s*[:\-]?\s*(.+)$", text, flags=re.I)
        if not m:
            return None
        content = m.group(1).strip()
        ok, err = termux.notify("ALEXIS", content)
        return "Notification bhej diya." if ok else f"Notification nahi gaya: {err}"

    # ---------- Vibrate ----------

    def _try_vibrate(self, text: str, low: str):
        if not re.search(r"\bvibrate\b|\bphone\s+hila\w*\b|\bhila\s+do\b", low):
            return None
        ok, err = termux.vibrate(500)
        return "Vibrate kar diya." if ok else f"Vibrate nahi hua: {err}"

    # ---------- Search / YouTube ----------

    def _try_search(self, text: str, low: str):
        m = re.search(r"\byoutube\b(?:\s+(?:pe|par|me|mein))?\s*[:\-]?\s*(.*)$", text, flags=re.I)
        if m:
            q = m.group(1).strip()
            if re.search(r"^(kholo|open|chalu\s+karo)\b", q, flags=re.I) or not q:
                url = "https://www.youtube.com"
            else:
                q = re.sub(r"^(search\s+karo|search|dhundo|khojo|dekho|chalao|play\s+karo|pe|par|me|mein)\s+", "", q, flags=re.I).strip()
                if not q:
                    url = "https://www.youtube.com"
                else:
                    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q)
            ok, err = termux.open_url(url)
            return "YouTube khol diya." if ok else f"YouTube nahi khula: {err}"
        m = re.search(r"\b(?:search|google|dhundo|khojo)\b(?:\s+(?:karo|kar\s+do))?\s+(?:karo\s+|kar\s+do\s+)?[:\-]?\s*(.+)$", text, flags=re.I)
        if not m:
            return None
        q = m.group(1).strip()
        q = re.sub(r"^(karo|kar\s+do|ke\s+liye|liye)\s+", "", q, flags=re.I).strip()
        if not q:
            return None
        if re.search(r"^(youtube|instagram|whatsapp|google)\b", q, flags=re.I) and " " not in q:
            return None
        url = "https://www.google.com/search?q=" + urllib.parse.quote(q)
        ok, err = termux.open_url(url)
        return f"Search khol diya: {q}" if ok else f"Search nahi khula: {err}"

    # ---------- Open URL / app ----------

    def _try_open(self, text: str, low: str):
        m = re.search(r"(https?://\S+)", text, flags=re.I)
        if m and re.search(r"\b(kholo|open|open\s+karo|khol\s+do)\b", low):
            ok, err = termux.open_url(m.group(1))
            return "Link khol diya." if ok else f"Link nahi khula: {err}"
        if "instagram" in low or "insta" in low:
            if not re.search(r"\b(kholo|open|chalu\s+karo|chalao)\b", low):
                return None
        m = re.search(r"^(?:open|kholo|chalu\s+karo|chalao|start\s+karo)\s+(?:app\s+)?(.+?)(?:\s+(?:app|kholo|open|ko|karo))?\s*$", text, flags=re.I)
        if not m:
            m = re.search(r"^(.+?)\s+(?:app\s+)?(?:kholo|open\s+karo|chalu\s+karo|chalao)\s*$", text, flags=re.I)
        if not m:
            return None
        name = " ".join(m.group(1).lower().split())
        pkg = APPS.get(name)
        if not pkg:
            return f"{name} app ka package pata nahi. ~/.config/alexis/commands.json me add kar sakte ho, ya custom command use karo."
        ok, err = termux.launch_app(pkg)
        if ok:
            return f"{name} khol diya."
        config.log(f"OPEN_ERR {name}: {err}")
        return f"{name} nahi khula. Phone me app install hai ya nahi, check karo."

    # ---------- Instagram (official Graph API) ----------

    def _try_instagram(self, text: str, low: str):
        if not re.search(r"\b(instagram|insta)\b", low):
            return None
        m = re.search(
            r"\b(?:instagram|insta)\b(?:\s+(?:pe|par|per|me|mein))?\s+"
            r"(post|reel|reels|photo|insights|stats|recent|schedule|help|status)\b(.*)$",
            text,
            flags=re.I,
        )
        if not m:
            if re.search(r"\b(kholo|open|chalu\s+karo|chalao)\b", low):
                return None
            return (
                "Instagram commands: instagram post https link | caption; "
                "instagram reel https link | caption; instagram schedule 30 https link | caption; "
                "instagram insights; instagram recent. Kholne ke liye: instagram kholo."
            )
        action = m.group(1).lower()
        rest = m.group(2).strip()

        if action in ("help", "status"):
            return (
                "Instagram commands: post/reel ke liye public https media link do, "
                "caption '|' ke baad likho. insights profile stats batata hai. "
                "recent last posts dikhata hai. schedule <minute> <url> | <caption>."
            )
        try:
            if action in ("insights", "stats"):
                d = instagram.profile_stats()
                return (
                    f"Instagram @{d.get('username', '?')}: followers {d.get('followers_count', '?')}, "
                    f"following {d.get('follows_count', '?')}, posts {d.get('media_count', '?')}."
                )
            if action == "recent":
                items = instagram.recent_media(3)
                if not items:
                    return "Instagram par koi post nahi mila."
                parts = []
                for i, it in enumerate(items, 1):
                    cap = (it.get("caption") or "").replace("\n", " ").strip()
                    if len(cap) > 60:
                        cap = cap[:57] + "..."
                    parts.append(
                        f"{i}) {cap or '(no caption)'} — {it.get('like_count', 0)} likes, "
                        f"{it.get('comments_count', 0)} comments"
                    )
                return "Recent posts: " + "; ".join(parts)
            if action == "schedule":
                mm = re.match(r"^(\d+)\s+(\S+)\s*(?:\|\s*(.*))?$", rest)
                if not mm:
                    return "Format: instagram schedule 30 https link | caption"
                minutes = int(mm.group(1))
                url = mm.group(2)
                caption = (mm.group(3) or "").strip()
                is_reel = bool(re.search(r"reel|video|\.mp4", (url + " " + text), flags=re.I))
                storage.add_item(
                    "ig_queue.json",
                    {"due": time.time() + minutes * 60, "url": url, "caption": caption, "reel": is_reel},
                )
                return f"Theek hai, {minutes} minute baad Instagram post ho jayega."
            # post / photo / reel
            parts = rest.split("|", 1)
            if len(parts) == 2:
                url, caption = parts[0].strip(), parts[1].strip()
            else:
                bits = rest.split(None, 1)
                url = bits[0] if bits else ""
                caption = bits[1].strip() if len(bits) > 1 else ""
            if not url:
                return "Media ka public https link do. Jaise: instagram post https link | caption"
            is_reel = action in ("reel", "reels")
            instagram.publish(url, caption, is_reel=is_reel)
            return "Instagram par post ho gaya." if not is_reel else "Instagram par reel post ho gaya."
        except instagram.InstagramError as exc:
            return str(exc)

    # ---------- Date / time ----------

    def _try_date_time(self, text: str, low: str):
        now = datetime.now()
        if re.search(r"\bdate\b|\btarikh\b|\baaj\s+(?:ka\s+)?din\b|\bkaun\s+sa\s+din\b", low):
            days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
            months = ["January", "February", "March", "April", "May", "June", "July",
                      "August", "September", "October", "November", "December"]
            return f"Aaj {days[now.weekday()]}, {now.day} {months[now.month - 1]} {now.year} hai."
        if re.search(r"\btime\b|\bsamay\b|\bkitne\s+baje\b|\bbaje\b", low) or low in ("time", "samay"):
            hr12 = now.hour % 12 or 12
            ampm = "am" if now.hour < 12 else "pm"
            return f"Abhi time hai {hr12}:{now.minute:02d} {ampm}."
        return None

    # ---------- Calculator ----------

    def _try_calc(self, text: str, low: str):
        expr = re.sub(r"^(calculate|calc|kitna\s+hota\s+hai|kitna\s+hai|batao)\s+", "", text.strip(), flags=re.I)
        expr = re.sub(r"\s*(kitna\s+hota\s+hai|kitna\s+hai|batao|karo)\s*$", "", expr, flags=re.I).strip()
        if not re.search(r"\d", expr):
            return None
        if not re.search(r"[\+\-\*/x×÷%\(\)]|plus|minus|into|times|divided", low):
            return None
        cleaned = re.sub(r"plus", "+", expr, flags=re.I)
        cleaned = re.sub(r"minus", "-", cleaned, flags=re.I)
        cleaned = re.sub(r"into|times|multiplied\s+by", "*", cleaned, flags=re.I)
        cleaned = re.sub(r"(?:divided\s+by|divide\s+by|bata\s+by)", "/", cleaned, flags=re.I)
        if not re.fullmatch(r"[0-9\.\s\+\-\*/x×÷%\(\)\^]+", cleaned.strip()):
            return None
        try:
            val = safe_calc(cleaned)
        except ZeroDivisionError:
            return "Zero se divide nahi kar sakta."
        except Exception:  # noqa: BLE001
            return None
        if val is None:
            return None
        return f"Iska jawab hai {_fmt_num(val)}."

    # ---------- Update ----------

    def _try_update(self, text: str, low: str):
        if not re.match(r"^(?:alexis\s+)?update(?:\s+karo|\s+kar\s+do)?$", low):
            return None
        app = str(config.APP_DIR)
        try:
            p = subprocess.run(
                ["git", "-C", app, "pull", "--ff-only"], capture_output=True, text=True, timeout=60
            )
        except Exception as exc:  # noqa: BLE001
            return f"Update nahi hua: {exc}"
        if p.returncode != 0:
            return f"Update nahi hua: {(p.stderr or p.stdout).strip()[:200]}"
        out = (p.stdout or "").strip()
        if "Already up to date" in out or "Already up-to-date" in out:
            return "ALEXIS pehle se latest hai."
        return "ALEXIS update ho gaya. Naya code chalu karne ke liye ALEXIS ko restart karo."

    # ---------- Help ----------

    def _try_help(self, text: str, low: str):
        if re.search(r"\b(help|madad|commands|kya\s+kar\s+sak\w*|tum\s+kya\s+kar)\b", low):
            return HELP_TEXT
        return None

    # ---------- Custom commands ----------

    def _try_custom(self, text: str, low: str):
        table = storage.load("commands.json", {})
        if not isinstance(table, dict) or not table:
            return None
        for phrase, command in table.items():
            if not isinstance(phrase, str) or not isinstance(command, str):
                continue
            if norm(phrase) and norm(phrase) in low:
                try:
                    p = subprocess.run(
                        ["sh", "-c", command], capture_output=True, text=True, timeout=120
                    )
                except Exception as exc:  # noqa: BLE001
                    return f"Command fail hua: {exc}"
                out = (p.stdout or p.stderr or "").strip()
                if not out:
                    return "Ho gaya." if p.returncode == 0 else "Command fail hua."
                return out[:400]
        return None
