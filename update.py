import datetime
import html as html_lib
import http.cookiejar
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE_URL = "https://www.tjk.org"
DETAIL_PAGE_URL = "https://www.tjk.org/TR/YarisSever/Query/Page/AsimMuracatDetay"
DETAIL_DATA_URL = "https://www.tjk.org/TR/YarisSever/Query/Data/AsimMuracatDetay"
SUMMARY_DATA_URL = "https://www.tjk.org/TR/YarisSever/Query/Data/AsimMuracatOzet"
DATA_PATH = "data.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.7,en;q=0.5",
    "Referer": DETAIL_PAGE_URL,
}


def make_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def fetch_with_backoff(opener, url: str, extra_headers=None, waits=(0, 20, 35)) -> str:
    hdrs = dict(HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)

    last_err = None
    for attempt, wait_sec in enumerate(waits, start=1):
        if wait_sec > 0:
            print(f"[INFO] 429 nedeniyle {wait_sec} sn bekleniyor (deneme {attempt}/{len(waits)})...")
            time.sleep(wait_sec)
        try:
            req = urllib.request.Request(url, headers=hdrs)
            with opener.open(req, timeout=30) as resp:
                raw = resp.read()
                charset = resp.headers.get_content_charset() or "utf-8"
                try:
                    return raw.decode(charset, errors="replace")
                except LookupError:
                    return raw.decode("utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            last_err = e
            print(f"[WARN] HTTP {e.code} ({url}) [deneme {attempt}]", file=sys.stderr)
            if e.code != 429:
                raise
        except Exception as e:
            last_err = e
            print(f"[WARN] Bağlantı hatası ({url}) [deneme {attempt}]: {e}", file=sys.stderr)
            if attempt == len(waits):
                raise
    raise last_err


def norm_tr(text: str) -> str:
    s = html_lib.unescape(text or "")
    s = s.replace("İ", "I").replace("ı", "i").replace("Ş", "S").replace("ş", "s")
    s = s.replace("Ğ", "G").replace("ğ", "g").replace("Ü", "U").replace("ü", "u")
    s = s.replace("Ö", "O").replace("ö", "o").replace("Ç", "C").replace("ç", "c")
    return re.sub(r"\s+", " ", s).strip().upper()


def strip_tags(fragment: str) -> str:
    cleaned = re.sub(r"<script.*?</script>", " ", fragment, flags=re.S | re.I)
    cleaned = re.sub(r"<style.*?</style>", " ", cleaned, flags=re.S | re.I)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    return re.sub(r"\s+", " ", html_lib.unescape(cleaned)).strip()


def load_existing() -> dict:
    if os.path.exists(DATA_PATH):
        try:
            with open(DATA_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {
        "name": "EL NINO",
        "station": "Torbalı Aşım İstasyonu",
        "season": "2027",
        "count": 0,
        "quota": 118,
        "remaining": 118,
        "updatedAt": "",
        "status": "12 Saatte Bir Güncellenir",
        "mares": [],
    }


def save_data(data: dict) -> None:
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def parse_el_nino_mares(page_html: str) -> list:
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, flags=re.S | re.I)
    mares = []
    seen = set()
    for row_html in rows:
        cells = [
            strip_tags(c)
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row_html, flags=re.S | re.I)
        ]
        if len(cells) < 3:
            continue
        row_norm = [norm_tr(c) for c in cells]
        if not any(c == "EL NINO" or "EL NINO" in c for c in row_norm[:3]):
            continue

        # Standard TJK AsimMuracatDetay layout:
        # [0]=Sıra, [1]=Aygır, [2]=Kısrak, [3]=Sahip, [4]=İstasyon, [5]=Son Aşım, [6]=Durum
        if row_norm[0] == "EL NINO" or "EL NINO" in row_norm[0]:
            mare_name = cells[1].strip()
            owner = cells[2].strip() if len(cells) > 2 else ""
            station = cells[3].strip() if len(cells) > 3 else ""
            last_covering = cells[4].strip() if len(cells) > 4 else ""
            status = cells[5].strip() if len(cells) > 5 else "ÇEKİLMEDİ"
        else:
            idx = 1 if ("EL NINO" in row_norm[1]) else 2
            mare_name = cells[idx + 1].strip() if len(cells) > idx + 1 else ""
            owner = cells[idx + 2].strip() if len(cells) > idx + 2 else ""
            station = cells[idx + 3].strip() if len(cells) > idx + 3 else ""
            last_covering = cells[idx + 4].strip() if len(cells) > idx + 4 else ""
            status = cells[idx + 5].strip() if len(cells) > idx + 5 else "ÇEKİLMEDİ"

        if not mare_name or len(mare_name) < 2:
            continue
        key = (norm_tr(mare_name), norm_tr(owner))
        if key in seen:
            continue
        seen.add(key)
        mares.append(
            {
                "name": mare_name,
                "owner": owner,
                "station": station,
                "lastCoveringDate": last_covering,
                "status": status or "ÇEKİLMEDİ",
            }
        )
    return mares


def parse_el_nino_row(page_html: str, default_quota: int = 118):
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, flags=re.S | re.I)
    candidates = []
    for row_html in rows:
        row_norm = norm_tr(strip_tags(row_html))
        if "EL NINO" in row_norm:
            cells = [
                strip_tags(c)
                for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row_html, flags=re.S | re.I)
            ]
            nums = []
            for c in cells:
                for m in re.findall(r"\b\d{1,4}\b", c.replace(".", "")):
                    val = int(m)
                    if 0 <= val <= 999:
                        nums.append(val)
            score = 2 if "TORBALI" in row_norm else 1
            candidates.append((score, cells, nums))

    if not candidates:
        return None

    candidates.sort(key=lambda x: x[0], reverse=True)
    _, cells, nums = candidates[0]
    if not nums:
        return None

    quota = default_quota
    if len(nums) >= 3 and nums[0] - nums[1] == nums[2]:
        quota, count, remaining = nums[0], nums[1], nums[2]
    elif len(nums) >= 2:
        for n in nums:
            if n == default_quota:
                quota = n
                break
        if nums[0] == quota and nums[1] <= quota:
            count = nums[1]
            remaining = quota - count
        elif nums[1] == quota and nums[0] <= quota:
            count = nums[0]
            remaining = quota - count
        else:
            non_quota = [n for n in nums if n != quota]
            count = non_quota[0] if non_quota else nums[0]
            remaining = max(0, quota - count)
    else:
        count = nums[0]
        remaining = max(0, quota - count)

    return {"count": count, "quota": quota, "remaining": remaining, "rawCells": cells}


def now_trt() -> str:
    trt = datetime.timezone(datetime.timedelta(hours=3))
    return datetime.datetime.now(trt).strftime("%d.%m.%Y %H:%M")


def main() -> int:
    data = load_existing()
    opener = make_opener()
    updated = False
    quota = int(data.get("quota") or 118)

    # 1) Doğrudan kısrak veri adresine istek at (429 gelirse 20s ve 35s bekleyip tekrar dener)
    try:
        detail_html = fetch_with_backoff(
            opener,
            DETAIL_DATA_URL,
            extra_headers={
                "X-Requested-With": "XMLHttpRequest",
                "Referer": DETAIL_PAGE_URL,
            },
            waits=(0, 20, 35),
        )
        tr_count = len(re.findall(r"<tr\b", detail_html, flags=re.I))
        print(f"[INFO] Detay veri yüklendi: {len(detail_html)} karakter, {tr_count} satır.")

        mares = parse_el_nino_mares(detail_html)
        if mares:
            data["mares"] = mares
            data["count"] = len(mares)
            data["remaining"] = max(0, quota - len(mares))
            updated = True
            print(f"[OK] EL NINO: {len(mares)} kısrak güncellendi!")
        else:
            sample_rows = [
                strip_tags(r)[:120]
                for r in re.findall(r"<tr[^>]*>(.*?)</tr>", detail_html, flags=re.S | re.I)[:3]
            ]
            print(f"[WARN] Detay verisinde EL NINO satırı bulunamadı. Örnek satırlar: {sample_rows}", file=sys.stderr)
    except Exception as e:
        print(f"[WARN] Detay veri alınamadı: {e}", file=sys.stderr)

    # 2) Eğer detaydan kısrak alınamadıysa özet veri adresini dene (20 sn sonra)
    if not updated:
        try:
            summary_html = fetch_with_backoff(
                opener,
                SUMMARY_DATA_URL,
                extra_headers={
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": "https://www.tjk.org/TR/YarisSever/Query/Page/AsimMuracatOzet",
                },
                waits=(20, 35),
            )
            tr_count = len(re.findall(r"<tr\b", summary_html, flags=re.I))
            print(f"[INFO] Özet veri yüklendi: {len(summary_html)} karakter, {tr_count} satır.")
            parsed = parse_el_nino_row(summary_html, default_quota=quota)
            if parsed:
                data["count"] = parsed["count"]
                data["quota"] = parsed["quota"]
                data["remaining"] = parsed["remaining"]
                updated = True
                print(f"[OK] Özet: {data['count']} / {data['quota']} (boş: {data['remaining']})")
            else:
                print("[WARN] Özet verisinde EL NINO satırı bulunamadı.", file=sys.stderr)
        except Exception as e:
            print(f"[WARN] Özet veri alınamadı: {e}", file=sys.stderr)

    if updated:
        data["updatedAt"] = now_trt()
        data["status"] = "12 Saatte Bir Güncellenir"
        save_data(data)
        print(f"[OK] data.json kaydedildi ({data['updatedAt']}).")
    else:
        print("[INFO] Değişiklik yapılmadı; mevcut data.json korundu.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
