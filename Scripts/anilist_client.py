"""
anilist_client.py — ربط ذكي بين مجلدات الوسائط و AniList.

مستوحى ومحسّن من خوارزميات تطبيق PYICON_SCRIPT (TitleProcessor + AnimeMatcher):
- تنظيف أسماء المجلدات من السنوات والجودة والأقواس والتصنيفات.
- استخراج الموسم/الجزء/السنة/نوع العمل بدقة (بما فيها صيغ S04 و Season - 3 والعربية).
- مطابقة ضبابية مرجّحة (difflib) مع مكافآت/عقوبات للموسم والجزء والسنة والنوع.
- استعلام AniList GraphQL + كاش على القرص + تحميل الأغلفة محليًا.
- صمود أمام انقطاع الشبكة وحدود المعدل (429).
"""

import os
import re
import json
import time
import urllib.request
import urllib.error
import difflib

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_PATH = os.path.join(SCRIPTS_DIR, "anilist_cache.json")
IMAGES_DIR = os.path.join(SCRIPTS_DIR, "anilist_images")
API_URL = "https://graphql.anilist.co"
USER_AGENT = "FlxAHK-AnimeTracker/1.0 (+https://anilist.co)"
MIN_SCORE = 50
MIN_INTERVAL = 0.75  # AniList: ~90 طلب/دقيقة

_last_request = 0.0

SEARCH_QUERY = """
query ($search: String, $type: MediaType, $perPage: Int) {
  Page(page: 1, perPage: $perPage) {
    media(search: $search, type: $type, isAdult: false) {
      id
      title { romaji english native }
      synonyms
      format
      status
      genres
      tags { name rank }
      startDate { year month day }
      endDate { year month day }
      coverImage { extraLarge large }
      bannerImage
      description
      episodes
      duration
      averageScore
      popularity
      siteUrl
      studios { nodes { name } }
    }
  }
}
"""

ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

ARABIC_SEASON_WORDS = {
    r"أول|الأول|الاول": 1,
    r"ثاني|الثاني": 2,
    r"ثالث|الثالث": 3,
    r"رابع|الرابع": 4,
    r"خامس|الخامس": 5,
    r"سادس|السادس": 6,
    r"سابع|السابع": 7,
    r"ثامن|الثامن": 8,
    r"تاسع|التاسع": 9,
    r"عاشر|العاشر": 10,
}


# ------------------------------------------------------------------ title processing

class TitleProcessor:
    @staticmethod
    def extract_years(title):
        if not title:
            return []
        pattern = r"\b(19[5-9]\d|20\d{2}|21\d{2}|2200)(?:\s*[-–]\s*(19[5-9]\d|20\d{2}|21\d{2}|2200))?\b"
        years = []
        for match in re.findall(pattern, title):
            if match[1]:
                years.extend([int(match[0]), int(match[1])])
            else:
                years.append(int(match[0]))
        return sorted(set(years))

    @staticmethod
    def extract_decimals(title):
        if not title:
            return []
        title_lower = title.lower()
        decimals = []
        for dec in re.findall(r"\b(\d+\.\d)\b", title_lower):
            try:
                value = float(dec)
                if dec.endswith(".5") or "movie" in title_lower or "season" in title_lower:
                    decimals.append(dec)
                elif value < 6.0 and not re.search(r"\b\d+\.\d+\b$", title_lower):
                    decimals.append(dec)
            except ValueError:
                continue
        return sorted(set(decimals))

    @staticmethod
    def extract_season(title):
        if not title:
            return None
        raw_title = title.strip()
        title = raw_title.lower()
        roman = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5,
                 "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
        patterns = [
            r"\bseason\s*[-–]?\s*(\d+)\b",
            r"\bالموسم\s*[-–]?\s*(\d+)\b",
            r"\bالجزء\s*[-–]?\s*(\d+)\b",
            r"\bs[-–]?(\d{1,2})\b",
            r"\b(\d+)(?:st|nd|rd|th)\b",
        ]
        for pattern in patterns:
            m = re.search(pattern, title, flags=re.IGNORECASE)
            if m:
                try:
                    season = int(m.group(1))
                    if 1 <= season <= 99:
                        return season
                except (ValueError, KeyError):
                    continue
        m = re.search(r"\b(II|III|IV|VI|VII|VIII|IX)\b", raw_title, flags=re.IGNORECASE)
        if not m:
            m = re.search(r"\b(V|X)\b", raw_title)
        if m:
            return roman.get(m.group(1).lower())
        return None

    @staticmethod
    def extract_part(title):
        if not title:
            return None
        m = re.search(r"part\s*(\d+)", title.lower())
        return int(m.group(1)) if m else None

    @staticmethod
    def clean_title(title, preserve_season_movie=False):
        if not title or not isinstance(title, str):
            return "", False, [], [], None

        title = title.translate(ARABIC_DIGITS)  # أرقام عربية -> لاتينية

        # كلمات المواسم العربية (قبل حذف العربية)
        if not re.search(r"\b(?:season|s)\s*[-–]?\s*\d+\b", title, flags=re.IGNORECASE):
            for word_pattern, season_num in ARABIC_SEASON_WORDS.items():
                if re.search(r"\b(" + word_pattern + r")\b", title, flags=re.IGNORECASE):
                    title += f" season {season_num}"
                    break
            else:
                m = re.search(r"الموسم\s*[-–]?\s*(\d+)", title)
                if m:
                    title += f" season {m.group(1)}"

        title = re.sub(r"[\u0600-\u06FF]", "", title)

        is_tv = bool(re.search(r"\b[tT][vV]\b", title))
        years = TitleProcessor.extract_years(title)
        decimals = TitleProcessor.extract_decimals(title)
        season = TitleProcessor.extract_season(title)

        title = re.sub(r"\b(season\s*[-–]?\s*1|s[-–]?1|1st\s+season)\b", "", title, flags=re.IGNORECASE)

        if preserve_season_movie:
            def preserve(text):
                important = [
                    (r"\b(season\s*[-–]?\s*\d+|s[-–]?\d+|movie|part\s*\d+)\b", re.IGNORECASE),
                    (r"\b(II|III|IV|V|VI|VII|VIII|IX|X)\b", 0),
                ]
                text = text.strip()
                if re.match(r"^\d{4}(–\d{4})?$", text):
                    return ""
                for pattern, flags in important:
                    m = re.search(pattern, text, flags)
                    if m:
                        result = m.group(0).lower()
                        result = re.sub(r"\b(season\s*[-–]?\s*1|s[-–]?1|1st\s+season)\b", "", result, flags=re.IGNORECASE)
                        result = re.sub(r"\b(season\s*[-–]\s*(\d+)|s[-–](\d+))\b", r"season \2\3", result)
                        return result.strip()
                return ""
            title = re.sub(r"\(([^)]*)\)", lambda m: f" {preserve(m.group(1))} ", title)
            title = re.sub(r"\[([^\]]*)\]", lambda m: f" {preserve(m.group(1))} ", title)

        title = re.sub(r"\b(19[5-9]\d|20\d{2}|21\d{2}|2200)(?:\s*[-–]\s*(19[5-9]\d|20\d{2}|21\d{2}|2200))?\b", "", title)
        title = re.sub(r"\b[tT][vV]\b|\b[Ss]eries\b", "", title)
        title = re.sub(r"(\(\s*\d+\.\d+\s*\)|\[\s*\d+\.\d+\s*\]|\b\d+\.\d+\b$)", "", title)
        title = re.sub(r"\b([6-9]\.[0-46-9]|10\.0)\b", "", title)
        if not preserve_season_movie:
            title = re.sub(r"\([^)]*\)|\[[^\]]*\]", "", title)
        title = title.lower().strip().replace("×", " ").replace("_", " ")
        title = re.sub(r"[^\w\s]", " ", title)
        title = re.sub(r"\s+", " ", title)
        return title.strip(), is_tv, years, decimals, season


# ------------------------------------------------------------------ similarity

def ratio(a, b):
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio() * 100.0


def partial_ratio(a, b):
    """تقريب partial_ratio: أفضل تطابق لسلسلة داخل الأخرى."""
    if not a or not b:
        return 0.0
    shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
    if shorter in longer:
        return 100.0
    sm = difflib.SequenceMatcher(None, shorter, longer)
    m = sm.find_longest_match(0, len(shorter), 0, len(longer))
    return (m.size / len(shorter)) * 100.0 if shorter else 0.0


# ------------------------------------------------------------------ matcher

SECONDARY_TITLES = [
    "break time", "petit", "manner movie", "pv", "ova", "special", "memory snow",
    "hyouketsu no kizuna", "cm", "trailer", "teaser", "recaps", "recap",
    "announcement", "encore", "episode", "star festival", "date to date",
]


def _title_variants(title, title_type):
    """يعيد العنوان كما هو + نسخة تحتفظ بمحتوى الأقواس (مثل Fuguushoku [Kanteishi])."""
    if not title:
        return []
    out = [(title_type, title)]
    variant = re.sub(r"[\[\]\(\)\{\}]", " ", title)
    variant = re.sub(r"\s+", " ", variant).strip()
    if variant and variant != title:
        out.append((title_type, variant))
    return out


def find_best_match(anime_name, results, min_score=MIN_SCORE):
    cleaned_input, is_tv, target_years, target_decimals, target_season = TitleProcessor.clean_title(
        anime_name, preserve_season_movie=True
    )
    if not cleaned_input:
        return None, 0

    best, highest = None, 0
    best_base = 0
    best_key_hit = False
    key_words = re.split(r"\s+", TitleProcessor.clean_title(anime_name)[0])[:6]
    input_length = len(cleaned_input.split())

    target_part = TitleProcessor.extract_part(anime_name)
    is_movie = "movie" in anime_name.lower()
    sequence_words = " ".join(key_words[:3])

    for anime in results:
        titles = []
        titles += _title_variants(anime.get("title", "") or "", "main")
        titles += _title_variants(anime.get("title_english", "") or "", "english")
        titles += _title_variants(anime.get("title_native", "") or "", "native")
        for syn in anime.get("title_synonyms", []) or []:
            titles += _title_variants(syn, "synonym")

        for title_type, title in titles:
            cleaned_title, _, _, title_decimals, title_season = TitleProcessor.clean_title(title)
            if not cleaned_title:
                continue

            score = max(partial_ratio(cleaned_input, cleaned_title),
                        ratio(cleaned_input, cleaned_title) * 0.9)
            raw_sim = score
            if score >= 90:
                score += 300
            if " ii" in cleaned_title and target_season == 2:
                score = max(score, 500)
            elif " iii" in cleaned_title and target_season == 3:
                score = max(score, 350)
            elif " iv" in cleaned_title and target_season == 4:
                score = max(score, 350)
            elif " v" in cleaned_title and target_season == 5:
                score = max(score, 350)

            key_word_bonus = sum(100 for word in key_words if word in cleaned_title)
            title_bonus = 500 if title_type in ("main", "english") else 150
            exact = cleaned_input == cleaned_title
            if exact:
                title_bonus += 5000 if title_type in ("main", "english") else 2000

            sequence_bonus = 800 if sequence_words and sequence_words in cleaned_title else 0
            secondary_penalty = 300 if any(s in cleaned_title for s in SECONDARY_TITLES) else 0
            length_penalty = 100 if (not exact and len(cleaned_title.split()) < input_length / 2) else 0

            season_bonus = season_penalty = 0
            if target_season and not is_movie:
                if title_season == target_season:
                    matching = sum(1 for w in key_words[:3] if w in cleaned_title)
                    season_bonus = 1000 if matching >= 3 and sequence_bonus else 500
                elif title_season and title_season != target_season:
                    season_penalty += 1000
                elif not title_season and target_season > 1:
                    season_penalty += 1000
            elif not target_season and not target_decimals:
                if title_season and title_season > 1:
                    season_penalty += 200

            part_bonus = 0
            if target_part:
                title_part = TitleProcessor.extract_part(title)
                if title_part == target_part:
                    part_bonus = 100
                elif title_part and title_part != target_part:
                    season_penalty += 400
                elif target_part == 2 and "part 2" in cleaned_title:
                    part_bonus = 50

            movie_bonus = 200 if is_movie and "movie" in cleaned_title else 0
            anime_type = (anime.get("type", "") or "").lower()
            if is_movie and anime_type != "movie":
                season_penalty += 200
            elif is_movie:
                season_penalty = max(0, season_penalty - 200)

            decimal_bonus = 100 if target_decimals and target_decimals == title_decimals else 0

            year_bonus = 0
            if target_years:
                anime_year = anime.get("year", 0) or (anime.get("startDate") or {}).get("year", 0)
                if anime_year in target_years:
                    year_bonus = 100
                elif anime_year and anime_year not in target_years:
                    season_penalty += 200

            type_bonus = 0
            if is_tv and anime_type == "tv":
                type_bonus = 200
            elif is_tv and anime_type != "tv":
                season_penalty += 200
            elif target_season == 1 and anime_type == "tv":
                type_bonus = 200

            key_word_penalty = 0
            required = key_words[:2]
            if required and not any(w in cleaned_title for w in required):
                key_word_penalty = 1500
            if score >= 90 and any(w in cleaned_title for w in key_words):
                key_word_penalty = min(key_word_penalty, 50)
            if title_type == "synonym" and exact:
                main_cleaned = TitleProcessor.clean_title(anime.get("title", ""))[0]
                if required and not any(w in main_cleaned for w in required):
                    key_word_penalty += 2000

            total = (
                score + key_word_bonus + title_bonus + movie_bonus + sequence_bonus
                + part_bonus + season_bonus + year_bonus + decimal_bonus + type_bonus
                - secondary_penalty - season_penalty - length_penalty - key_word_penalty
            )

            type_priority = 0
            if anime_type == "tv" and not is_movie:
                type_priority = 200
            elif anime_type == "movie" and is_movie:
                type_priority = 200
            elif anime_type in ("ova", "special"):
                type_priority = -100

            final = total + type_priority

            if final > highest:
                highest = final
                best = anime
                best_base = raw_sim
                best_key_hit = exact or any(w in cleaned_title for w in key_words[:2])
            elif final == highest and best:
                cur_year = anime.get("year", 9999) or (anime.get("startDate") or {}).get("year", 9999)
                best_year = best.get("year", 9999) or (best.get("startDate") or {}).get("year", 9999)
                if cur_year < best_year:
                    best = anime
                    best_base = raw_sim
                    best_key_hit = exact or any(w in cleaned_title for w in key_words[:2])

    # حارس الثقة: نرفض المطابقة إن كان التشابه الخام ضعيفاً أو لم تظهر أي كلمة مفتاحية
    confident = best is not None and highest >= min_score and best_base >= 70 and best_key_hit

    if confident:
        best = dict(best)
        best["match_score"] = round(highest, 1)
        best["base_similarity"] = round(best_base, 1)
        return best, highest
    return None, highest


# ------------------------------------------------------------------ AniList API

def _throttle():
    global _last_request
    elapsed = time.time() - _last_request
    if elapsed < MIN_INTERVAL:
        time.sleep(MIN_INTERVAL - elapsed)
    _last_request = time.time()


def _post(query, variables, timeout=15):
    body = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _transform(media):
    title = media.get("title", {}) or {}
    start = media.get("startDate", {}) or {}
    cover = media.get("coverImage", {}) or {}
    studios = (media.get("studios", {}) or {}).get("nodes", []) or []
    tags = media.get("tags", []) or []
    return {
        "id": media.get("id"),
        "title": title.get("romaji", "") or title.get("english", "") or title.get("native", ""),
        "title_english": title.get("english", "") or "",
        "title_native": title.get("native", "") or "",
        "title_synonyms": media.get("synonyms", []) or [],
        "type": (media.get("format", "") or "").lower(),
        "format": media.get("format", "") or "",
        "status": (media.get("status", "") or "").lower(),
        "genres": media.get("genres", []) or [],
        "tags": [t.get("name") for t in tags if t.get("name")][:12],
        "year": start.get("year", 0) or 0,
        "startDate": start,
        "cover_url": cover.get("extraLarge") or cover.get("large") or "",
        "banner_url": media.get("bannerImage") or "",
        "description": media.get("description") or "",
        "episodes": media.get("episodes"),
        "duration": media.get("duration"),
        "average_score": media.get("averageScore"),
        "popularity": media.get("popularity"),
        "site_url": media.get("siteUrl") or "",
        "studios": [s.get("name") for s in studios if s.get("name")],
    }


def search_anilist(query, per_page=20):
    """يبحث في AniList ويعيد قائمة أعمال (dicts) أو [] عند الفشل."""
    if not query or not query.strip():
        return []
    _throttle()
    try:
        data = _post(SEARCH_QUERY, {
            "search": " ".join(query.split()[:6]).strip(),
            "type": "ANIME",
            "perPage": per_page,
        })
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            try:
                wait = min(int(exc.headers.get("Retry-After", "5")), 30)
            except (TypeError, ValueError):
                wait = 5
            time.sleep(wait)
            try:
                data = _post(SEARCH_QUERY, {
                    "search": " ".join(query.split()[:6]).strip(),
                    "type": "ANIME",
                    "perPage": per_page,
                })
            except Exception:
                return []
        else:
            return []
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return []

    if data.get("errors"):
        return []
    media = (data.get("data", {}) or {}).get("Page", {}).get("media", []) or []
    return [_transform(m) for m in media]


STOPWORDS = {
    "no", "wa", "ga", "de", "to", "ni", "wo", "na", "mo", "ka",
    "the", "a", "an", "of", "in", "on", "and", "or", "at", "by",
}


def query_ladder(name, hint=""):
    """سلّم استعلامات من الأكثر تحديدًا إلى الأقل (AniList صارم مع الجمل الطويلة)."""
    cleaned = TitleProcessor.clean_title(name, preserve_season_movie=True)[0]
    tokens = cleaned.split()
    no_stop = [t for t in tokens if t not in STOPWORDS]
    queries = []

    def add(q):
        q = (q or "").strip()
        if q and q not in queries:
            queries.append(q)

    add(cleaned)
    add(" ".join(no_stop))
    if len(no_stop) > 1:
        add(" ".join(no_stop[1:]))       # تجاوز كلمة أولى قد تكون مدموجة (Maougun -> Maou Gun)
        add(" ".join(no_stop[:2]))       # أول كلمتين (Hell Mode)
    if len(no_stop) > 3:
        add(" ".join(no_stop[1:4]))      # أفضل 3 كلمات بعد الأولى
        add(" ".join(no_stop[:3]))
    if no_stop:
        add(no_stop[0])                  # كلمة مميزة واحدة (rezero)
    if hint:
        h = TitleProcessor.clean_title(hint, preserve_season_movie=True)[0]
        if h:
            add(h)
            ht = [t for t in h.split() if t not in STOPWORDS]
            add(" ".join(ht))
            if len(ht) > 1:
                add(" ".join(ht[:2]))
    return queries


def search_with_fallback(name, hint="", max_queries=6):
    """يجرّب سلّم الاستعلامات حتى يجد نتائج. يعيد (results, query_used)."""
    for q in query_ladder(name, hint)[:max_queries]:
        results = search_anilist(q)
        if results:
            return results, q
    return [], ""


def search_and_match(name, hint="", max_queries=8):
    """يبحث عبر السلّم ويوقف عند أول استعلام يعطي مطابقة مقبولة.

    يعيد (best, candidates, query_used). إن لم تنجح أي مطابقة، يعيد أفضل مرشحين
    من أول استعلام أعطى نتائج (للعرض اليدوي) مع best=None.
    """
    match_name = name if TitleProcessor.clean_title(name)[0] else (hint or name)
    first_candidates = []
    used = ""
    for q in query_ladder(name, hint)[:max_queries]:
        results = search_anilist(q)
        if not results:
            continue
        if not first_candidates:
            first_candidates = results
        used = q
        best, _ = find_best_match(match_name, results)
        if best:
            return best, results, q
    return None, first_candidates, used


# ------------------------------------------------------------------ cache

def _key(path):
    return os.path.normcase(os.path.abspath(path)).lower()


def cache_key(path):
    """مفتاح الكاش الموحّد لمسار مجلد."""
    return _key(path)


def load_cache():
    if not os.path.exists(CACHE_PATH):
        return {}
    try:
        with open(CACHE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(cache):
    try:
        tmp = CACHE_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False, indent=1)
        os.replace(tmp, CACHE_PATH)
    except OSError:
        pass


def merge_cache(entries):
    cache = load_cache()
    cache.update(entries)
    save_cache(cache)


def get_cached(folder_path, name=""):
    cache = load_cache()
    entry = cache.get(_key(folder_path))
    if not entry:
        return None
    if name and entry.get("name") and entry["name"] != name:
        return None
    return entry


def download_cover(matched, timeout=15):
    url = (matched or {}).get("cover_url")
    aid = (matched or {}).get("id")
    if not url or not aid:
        return ""
    try:
        os.makedirs(IMAGES_DIR, exist_ok=True)
    except OSError:
        return ""
    dest = os.path.join(IMAGES_DIR, f"{aid}.jpg")
    if os.path.exists(dest) and os.path.getsize(dest) > 1024:
        return dest
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        if data:
            with open(dest, "wb") as f:
                f.write(data)
            return dest
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        pass
    return ""


def build_entry(folder_path, name, hint=""):
    """ينشئ مدخل كاش كامل: بحث ذكي + مطابقة + تحميل غلاف."""
    best, candidates, used_query = search_and_match(name, hint)
    entry = {
        "name": name,
        "query": used_query,
        "matched": best,
        "candidates": candidates[:8],
        "score": best.get("match_score") if best else 0,
        "ts": int(time.time()),
        "image_path": "",
    }
    if best:
        entry["image_path"] = download_cover(best)
    return entry


def re_match(folder_path, name, hint=""):
    """إعادة مطابقة قسرية وإرجاع المدخل."""
    return build_entry(folder_path, name, hint)


def set_manual_match(folder_path, name, matched, candidates=None):
    entry = {
        "name": name,
        "matched": matched,
        "candidates": (candidates or [])[:8],
        "score": (matched or {}).get("match_score", 0),
        "ts": int(time.time()),
        "image_path": download_cover(matched) if matched else "",
    }
    merge_cache({_key(folder_path): entry})
    return entry
