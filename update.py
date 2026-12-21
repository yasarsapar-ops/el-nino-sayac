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
SUMMARY_URL = "https://www.tjk.org/TR/YarisSever/Query/Page/AsimMuracatOzet"
DETAIL_URL = "https://www.tjk.org/TR/YarisSever/Query/Page/AsimMuracatDetay"
DATA_PATH = "data.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.7,en;q=0.5",
    "Referer": "https://www.tjk.org/",
}


def make_opener():
    cj = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))


def fetch_text(opener, url: str, extra_headers=None) -> str:
    hdrs = dict(HEADERS)
    if extra_headers:
        hdrs.update(extra_headers)
    req = urllib.request.Request(url, headers=hdrs)
    with opener.open(req, timeout=25) as resp:
        raw = resp.read()
        charset = resp.headers.get_content_charset() or "utf-8"
        try:
            return raw.decode(charset, errors="replace")
        except LookupError:
            return raw.decode("utf-8", errors="replace")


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
        "status": "Otomatik güncelleme aktif",
        "mares": [],
    }


def save_data(data: dict) -> None:
    with open(DATA_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def find_ajax_urls(page_html: str) -> list:
    patterns = [
        r'''["'](/TR/YarisSever/Query/(?:Data|ConnectedPage)/[^"'#\s<>]+)["']''',
        r'''["'](https?://www\.tjk\.org/TR/YarisSever/Query/(?:Data|ConnectedPage)/[^"'#\s<>]+)["']''',
        r'''data-(?:url|source)=["']([^"'#\s<>]+)["']''',
    ]
    found = []
    seen = set()
    for pat in patterns:
        for m in re.findall(pat, page_html, flags=re.I):
            u = urllib.parse.urljoin(BASE_URL, html_lib.unescape(m))
            if u not in seen and "asim" in u.lower():
                seen.add(u)
                found.append(u)
    return found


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


def parse_el_nino_mares(page_html: str) -> list:
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page_html, flags=re.S | re.I)
    mares = []
    seen = set()
    for row_html in rows:
        cells = [
            strip_tags(c)
            for c in re.findall(r"<td[^>]*>(.*?)</td>", row_html, flags=re.S | re.I)
        ]
        if len(cells) < 5:
            continue
        if norm_tr(cells[1]) != "EL NINO":
            continue
        mare_name = cells[2].strip()
        if not mare_name:
            continue
        owner = cells[3].strip() if len(cells) > 3 else ""
        station = cells[4].strip() if len(cells) > 4 else ""
        last_covering = cells[5].strip() if len(cells) > 5 else ""
        status = cells[6].strip() if len(cells) > 6 else "BEKLENİYOR"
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
                "status": status or "BEKLENİYOR",
            }
        )
    return mares


def now_trt() -> str:
    trt = datetime.timezone(datetime.timedelta(hours=3))
    return datetime.datetime.now(trt).strftime("%d.%m.%Y %H:%M")


def main() -> int:
    data = load_existing()
    opener = make_opener()
    updated = False

    # 1) Özet sayfasını çerezli oturumla çek
    try:
        summary_html = fetch_text(opener, SUMMARY_URL)
        tr_count = len(re.findall(r"<tr\b", summary_html, flags=re.I))
        print(f"[INFO] Özet yüklendi: {len(summary_html)} karakter, {tr_count} satır.")

        parsed = parse_el_nino_row(summary_html, default_quota=int(data.get("quota") or 118))
        if not parsed:
            # AJAX/alt veri uçlarını kontrol et
            ajax_urls = find_ajax_urls(summary_html)
            print(f"[INFO] Özet alt adresler: {ajax_urls[:5]}")
            for au in ajax_urls[:3]:
                time.sleep(3)
                try:
                    sub_html = fetch_text(opener, au, {"Referer": SUMMARY_URL, "X-Requested-With": "XMLHttpRequest"})
                    parsed = parse_el_nino_row(sub_html, default_quota=int(data.get("quota") or 118))
                    if parsed:
                        print(f"[OK] Özet alt adresten bulundu: {au}")
                        break
                except Exception as e:
                    print(f"[WARN] Alt adres hatası ({au}): {e}", file=sys.stderr)

        if parsed:
            data["count"] = parsed["count"]
            data["quota"] = parsed["quota"]
            data["remaining"] = parsed["remaining"]
            updated = True
            print(f"[OK] Özet: {data['count']} / {data['quota']} (boş: {data['remaining']})")
        else:
            print("[WARN] Özet sayfasında EL NINO satırı bulunamadı.", file=sys.stderr)
    except urllib.error.HTTPError as e:
        print(f"[WARN] Özet HTTP hatası ({e.code}); mevcut sayılar korundu.", file=sys.stderr)
    except Exception as e:
        print(f"[WARN] Özet bağlantı hatası ({e}); mevcut sayılar korundu.", file=sys.stderr)

    # HTTP 429 yememek için iki sayfa arasında 8 saniye bekle
    time.sleep(8)

    # 2) Detay sayfasını çek
    try:
        detail_html = fetch_text(opener, DETAIL_URL, {"Referer": SUMMARY_URL})
        tr_count = len(re.findall(r"<tr\b", detail_html, flags=re.I))
        print(f"[INFO] Detay yüklendi: {len(detail_html)} karakter, {tr_count} satır.")

        mares = parse_el_nino_mares(detail_html)
        if not mares:
            ajax_urls = find_ajax_urls(detail_html)
            print(f"[INFO] Detay alt adresler: {ajax_urls[:5]}")
            for au in ajax_urls[:3]:
                time.sleep(3)
                try:
                    sub_html = fetch_text(opener, au, {"Referer": DETAIL_URL, "X-Requested-With": "XMLHttpRequest"})
                    mares = parse_el_nino_mares(sub_html)
                    if mares:
                        print(f"[OK] Detay alt adresten bulundu: {au}")
                        break
                except Exception as e:
                    print(f"[WARN] Detay alt adres hatası ({au}): {e}", file=sys.stderr)

        if mares:
            data["mares"] = mares
            if not updated or len(mares) > int(data.get("count") or 0):
                data["count"] = len(mares)
                data["remaining"] = max(0, int(data.get("quota") or 118) - data["count"])
            updated = True
            print(f"[OK] Detay: {len(mares)} kısrak güncellendi.")
        else:
            print("[WARN] Detay sayfasında EL NINO kısrak satırı bulunamadı.", file=sys.stderr)
    except urllib.error.HTTPError as e:
        print(f"[WARN] Detay HTTP hatası ({e.code}); mevcut kısrak listesi korundu.", file=sys.stderr)
    except Exception as e:
        print(f"[WARN] Detay bağlantı hatası ({e}); mevcut kısrak listesi korundu.", file=sys.stderr)

    if updated:
        data["updatedAt"] = now_trt()
        data["status"] = "Otomatik güncelleme aktif"
        save_data(data)
        print(f"[OK] data.json kaydedildi ({data['updatedAt']}).")
    else:
        print("[INFO] Değişiklik yapılmadı; mevcut data.json korundu.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
