# ALEXIS — Termux hands-free voice assistant

ALEXIS aapke phone ke Termux me chalta hai. Web page nahi hai. Aap bolte ho,
ALEXIS kaam karta hai aur bolkar jawab deta hai. Screen band hone par bhi chalta
rahega (wake-lock ke saath, battery setting ke hisaab se).

## Kya karta hai

- **Voice loop (hands-free):** default me ALEXIS so kar baithta hai. Bolo **"Alexis"**,
  phir apna kaam bolo. Kaam karke ALEXIS khud wapas so jata hai. Jaise
  "Alexis, 10 minute baad paani peena yaad dila". (Sirf "Alexis" bolo to "Haan, bolo"
  bolega, phir command sunega.) Chahe to `alexis config mode always` karo: phir wake
  word ki zaroorat nahi.
- **Phone kaam:** SMS bhejo, call lagao, battery, torch, volume, clipboard,
  notification, vibrate, app kholo, Google/YouTube search.
- **Apni location:** "meri location batao" (sirf apne phone ki location, Termux:API se).
- **Reminder aur timer:** "10 minute baad dawai lene ki yaad dila", "5 minute ka timer lagao".
  Reminder aane par ALEXIS bolta hai aur notification bhejta hai.
- **Notes:** "note banao doodh lana hai", "notes dikhao".
- **Instagram (official API):** apne Business/Creator account par post/reel publish karo,
  schedule karo, profile stats aur recent posts dekho.
- **Calculator, time, date, update.**
- **Custom commands:** `~/.config/alexis/commands.json` me apni marzi ke command jodo.

## Install (Termux)

1. F-Droid se **Termux**, **Termux:API**, **Termux:Boot** install karo.
2. Termux kholo aur chalao:

```bash
pkg install -y git python termux-api
git clone https://github.com/sachin123170/alexis.git alexis
cd alexis
bash install.sh
```

3. `alexis doctor` chalao. Sab `OK` dikhna chahiye.
4. `alexis test` chalao. Speaker bolega aur mic ek baat sunega. Dono `OK` aane chahiye.
5. `alexis` chalao. Permissions maange to Allow karo.
6. Phone restart par khud chalu ho, iske liye Termux:Boot app kholkar ek baar on karo
   aur Android battery setting me Termux ko **Unrestricted** karo.
7. Background me chalane ke liye: `alexis` chalao, phir **Home** dabao. Termux
   notification ko swipe mat karo aur recent apps se Termux ko band mat karo.
   Termux band karne par Android ALEXIS ko bhi band kar deta hai.

## Commands (bolkar ya `alexis run "..."` se)

```text
time batao
aaj ki date batao
battery batao
meri location batao
Rahul ko message bhejo ki main aa raha hoon
9876543210 ko message bhejo ki main aa raha hoon
Rahul ko call karo
10 minute baad paani peena yaad dila
5 minute ka timer lagao
reminders dikhao
note banao doodh lana hai
notes dikhao
torch jalao / torch band karo
volume badhao / volume 5 karo
instagram kholo
instagram post https://public-image-link.jpg | mera naya post
instagram reel https://public-video-link.mp4 | reel caption
instagram schedule 30 https://public-image-link.jpg | kal ka post
instagram insights
instagram recent
clipboard me likho mera text
notification bhejo meeting ho gayi
google karo mausam
youtube pe gaana search karo
2 plus 2 kitna hota hai
update karo
help
```

## Settings

```bash
alexis config                    # current settings
alexis config mode wake          # default: pehle "Alexis" bolo, kaam ke baad khud so jao
alexis config mode always        # har baat ko command samjho (wake word nahi chahiye)
alexis config lang en-IN         # English voice
alexis config rate 1.1           # bolne ki speed
alexis config speak true         # jawab bolkar sunao
```

## Instagram connect (official API)

1. Instagram account ko **Business** ya **Creator** banao.
2. Meta Developer App banao aur Instagram Graph API add karo. Permissions:
   `instagram_basic`, `instagram_content_publish`, `pages_show_list`.
3. Long-lived **access token** aur **Instagram user id** lo.
4. `~/.config/alexis/alexis.env` me dalo:

```text
IG_ACCESS_TOKEN=your_token
IG_USER_ID=your_ig_user_id
IG_GRAPH_VERSION=v21.0
```

Media ka **public `https://` link** chahiye, kyunki Instagram server khud fetch karta hai.
Local file ko pehle kisi public link par daalo.

## Custom commands

`~/.config/alexis/commands.json`:

```json
{
  "mausam batao": "curl -s 'https://wttr.in/?format=3'",
  "mera folder kholo": "ls ~/storage/downloads"
}
```

Bolne par "mausam batao" ya "mera folder kholo" → ALEXIS command chala kar output bolta hai.

## Data kahan hai

- Settings, notes, reminders, Instagram queue: `~/.config/alexis/`
- Log: `~/.config/alexis/alexis.log`

## Seema (limits)

- **Hacking tools nahi hain.** Ye app sirf apne phone ke normal kaam aur official API use karta hai.
- **Doosre logon ki location tracking nahi hai.** Sirf apne phone ki location milti hai.
- Instagram sirf **official Graph API** se chalta hai. Password se login, scraping, ya
  fake followers wale kaam nahi hain.
- Screen off par mic Android/OEM par depend karta hai. Termux ko battery optimization
  se exempt karo. Kuch phones par screen off par speech-to-text band ho jata hai.
- Har command ke liye Termux:API ka permission pehli baar allow karna padta hai.
- `termux-speech-to-text` Android ka speech service use karta hai aur wo sirf
  **English (en-US)** sunta hai. Isliye commands English words me bolo: "time batao",
  "battery batao", "open instagram", "note banao". Hindi sentence bolne par mic
  khulta hai par kuch samajh nahi aata. Aisa ho to terminal me `[kuch sunai nahi diya]`
  dikhega.
- Agar speaker ya mic me dikkat ho to `alexis test` chalao aur output bhejo.
- Log: `~/.config/alexis/alexis.log` (HEARD, REPLY, LISTEN_ERR lines).
