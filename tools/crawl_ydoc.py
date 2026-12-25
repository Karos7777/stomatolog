"""Собрать стоматологов Бишкека с YDoc (ydoc.kg): образование, проверенные документы, что лечит, отзывы.

    python -m tools.crawl_ydoc            # все анкеты стоматологов
    python -m tools.crawl_ydoc --reuse    # не скачивать заново анкеты, которые уже есть в data/ydoc_doctors.json

Что берём с каждой публичной анкеты врача:
  • специальности и стаж;
  • образование (вуз, год, специальность, тип: базовое / ординатура / курсы) и отметку
    YDoc «Документы проверены» — площадка сверяет сканы дипломов;
  • «Профиль лечения»: какие болезни врач указал и какую долю приёма они занимают (например, пульпит — 36%);
  • места работы (название, адрес, координаты) — по ним врач привязывается к клинике из 2ГИС;
  • отзывы: дата, оценка, как YDoc их подтвердил (запись на приём, звонок пациенту) и темы, о которых пишет
    пациент (лечение каналов, микроскоп, коффердам, снимок). Сами тексты отзывов не сохраняем.

Осенью 2026 YDoc перешёл на новую вёрстку. Данные анкеты лежат в странице готовым JSON (__NUXT_DATA__), поэтому
разбираем его, а не разметку. Если сайт снова изменится и анкеты станут приходить пустыми, сбор остановится
и старая база останется на месте.
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

BASE = "https://ydoc.kg"
LIST_URL = BASE + "/bishkek/{slug}/?page={page}"
# Общий список «Стоматолог» содержит только врачей с этим тегом. Врачи, у которых указано лишь «Детский стоматолог»,
# «Стоматолог-ортодонт» или «Стоматолог-эндодонтист», в нём не появляются, поэтому обходим списки по каждой специальности.
# «ortoped» (без «стоматолог») не берём: там травматологи-ортопеды, а не стоматологи.
LIST_SLUGS = ("stomatolog", "detskiy-stomatolog", "ortodont", "stomatolog-hirurg", "stomatolog-implantolog",
              "stomatolog-ortoped", "stomatolog-endodontist", "stomatolog-gigienist", "chelyustno-licevoy-hirurg",
              "paradontolog", "gnatolog", "detskiy-ortodont", "detskiy-stomatolog-ortoped", "detskiy-stomatolog-hirurg",
              "detskiy-chelyustno-licevoy-hirurg", "detskiy-paradontolog",
              # врачи, которые сами указали эти болезни в «Профиле лечения»
              "lechenie/pulpit-zuba", "lechenie/periodontit")
OUT = Path(__file__).resolve().parent.parent / "data" / "ydoc_doctors.json"
UA = "DentBishkek/2.0 (personal non-commercial research; github.com/Karos7777/stomatolog)"


def _get(url: str, opener: Callable = urllib.request.urlopen) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with opener(req, timeout=40) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).replace("\u200b", "").strip()


def doctor_links(list_html: str) -> List[str]:
    found = re.findall(r'href="?(?:https://ydoc\.kg)?(/bishkek/vrach/[^"#? >]+/)', list_html)
    return list(dict.fromkeys(found))


# ---------------------------------------------------------------- встроенные в страницу данные

_WRAPPERS = {"ShallowReactive", "Reactive", "Ref", "ShallowRef", "NuxtError"}


def page_context(page: str) -> Dict:
    """Данные страницы из <script id="__NUXT_DATA__">. Формат — плоский список, где значения ссылаются друг на друга
    номерами. Возвращает {}, если блока нет или он устроен иначе."""
    m = re.search(r'<script[^>]*id="?__NUXT_DATA__"?[^>]*>(.*?)</script>', page, re.S)
    if not m:
        return {}
    try:
        flat = json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}
    if not isinstance(flat, list):
        return {}
    memo: Dict[int, Any] = {}

    def value(i):
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(flat):
            return None
        if i in memo:
            return memo[i]
        raw = flat[i]
        if isinstance(raw, dict):
            memo[i] = out = {}
            out.update({k: value(v) for k, v in raw.items()})
            return out
        if isinstance(raw, list):
            if raw and isinstance(raw[0], str):       # служебная обёртка: ["Reactive", 5]
                memo[i] = None
                memo[i] = value(raw[1]) if raw[0] in _WRAPPERS and len(raw) > 1 else None
                return memo[i]
            memo[i] = items = []
            items.extend(value(v) for v in raw)
            return items
        memo[i] = raw
        return raw

    root = value(0)
    state = (root or {}).get("state") if isinstance(root, dict) else None
    return (state or {}).get("$spage-context") or {}


# О чём пишет пациент. Тексты не храним, только темы: этого хватает, чтобы понять, что врачу действительно лечили каналы.
REVIEW_TOPICS = {
    "endo": re.compile(r"(?<![а-я])канал(?:а|ы|ов|ах|ам|у|ами)?(?![а-я])|пульпит|периодонтит|эндодонт|депульп"
                       r"|(?:удал|убра|убир|уби[лт]|огол|воспал|поч?истил)[а-я]*\s+(?:\S+\s+)?нерв"
                       r"|(?<![а-я])нерв(?:а|ы|у)?\s+(?:\S+\s+)?(?:удал|убра|убир|уби[лт]|огол|воспал)"),
    "microscope": re.compile(r"микроскоп"),
    "rubber_dam": re.compile(r"коффердам|кофердам|раббердам|рабердам"),
    "xray": re.compile(r"рентген|снимок|снимк|(?<![а-я])кт(?![а-я])|томограф"),
}
_ABROAD = re.compile(r"росси|казахстан|узбекистан|беларус", re.I)


def review_topics(text: str) -> List[str]:
    t = _text(text).lower().replace("ё", "е")
    return [k for k, rx in REVIEW_TOPICS.items() if rx.search(t)]


def _reviews(ctx: Dict) -> List[Dict]:
    out = []
    for r in (ctx.get("rates") or {}).get("__items__") or []:
        if not r or r.get("is_deleted") or r.get("is_hidden_for_verification"):
            continue
        rate = r.get("avg_rate")              # от −2 («ужасно») до 2 («отлично»)
        place = " ".join(_text(r.get(k)) for k in ("lpuaddr_text", "get_lpu_address"))
        statuses = [_text(s) for s in r.get("review_verification_statuses") or []]
        out.append({
            "id": str(r.get("id")),
            "date": (r.get("dt_created") or "")[:10] or None,
            "rating": round(rate + 3, 1) if isinstance(rate, (int, float)) else None,
            "verified": bool(statuses) and not r.get("is_unconfirmed"),
            "verification": statuses,
            "negative": bool(r.get("is_negative")),
            "topics": review_topics(" ".join(str(r.get(k) or "") for k in ("comment", "comment_plus", "comment_minus"))),
            "abroad": bool(_ABROAD.search(place)),
        })
    return out


def _educations(ctx: Dict) -> List[Dict]:
    out = []
    for e in ctx.get("doctor_educations") or []:
        spec = next((x["name"] for x in (e.get("official_spec"), e.get("base_spec")) if x and x.get("name")), None)
        kind = _text(e.get("get_edtype_display"))
        out.append({"institution": _text((e.get("university") or {}).get("name") or e.get("university_text")
                                         or (e.get("lpu") or {}).get("name")) or None,
                    "year": int(e["year2"]) if str(e.get("year2") or "").isdigit() else None,
                    "specialty": _text(spec or e.get("name")) or None,
                    "kind": kind[:1].upper() + kind[1:] or None})
    for c in ctx.get("doctor_courses") or []:
        out.append({"institution": None, "year": int(c["year"]) if str(c.get("year") or "").isdigit() else None,
                    "specialty": _text(c.get("name")) or None, "kind": "Курсы повышения квалификации"})
    return out


def _treats(ctx: Dict) -> List[Dict]:
    """«Профиль лечения» — доля каждой болезни в процентах, как её показывает YDoc."""
    items = [(m.get("mtype") or {}, m.get("frequency") or 0) for m in ctx.get("doctor_manipulations") or []]
    total = sum(f for _, f in items) or 1
    return [{"name": _text(t.get("name")), "slug": t.get("translit"), "share": round(100 * f / total)}
            for t, f in items if t.get("name")]


def _workplaces(ctx: Dict) -> List[Dict]:
    raw = ctx.get("lpu_addresses_serialized")
    try:
        data = json.loads(raw) if isinstance(raw, str) else []
    except json.JSONDecodeError:
        data = []
    out = []
    for w in data:
        lpu = w.get("lpu") or {}
        places = [wp for wp in w.get("workplaces") or [] if wp.get("spec")]
        ages = [wp["age_min"] for wp in places if wp.get("age_min") is not None]
        out.append({"lpu_id": w.get("lpu_id"), "slug": lpu.get("translit"), "name": _text(lpu.get("name")),
                    "address": _text(w.get("address")), "lat": w.get("lat"), "lng": w.get("lon"),
                    "specialties": sorted({wp["spec"]["name"] for wp in places}),
                    "age_from": min(ages) if ages else None,
                    "price_from": (w.get("tabs_data") or {}).get("price")})
    return out


CATEGORIES = {1: "вторая категория", 2: "первая категория", 3: "высшая категория", 6: "третья категория"}


def parse_profile(page: str, url: str) -> Dict:
    ctx = page_context(page)
    doctor, shown = ctx.get("doctor") or {}, ctx.get("doctor_display") or {}
    docs = [d for d in ctx.get("doctor_documents") or [] if d]
    workplaces = _workplaces(ctx)
    specs = [_text(s.get("name")) for s in ctx.get("doctor_town_specialities") or [] if s and s.get("name")]
    category = (shown.get("category_document") or {})
    modified = doctor.get("dt_modified")
    return {
        "url": BASE + url if url.startswith("/") else url,
        "name": _text(doctor.get("fio")) or None,
        "specialties": specs or sorted({s for w in workplaces for s in w["specialties"]}),
        "experience_years": shown.get("experience_data") or None,
        "documents_verified": {"education": bool(shown.get("has_trust_sign")),
                               "category": bool(ctx.get("doctor_category_confirmed")),
                               "science": bool(ctx.get("doctor_science_confirmed")),
                               "category_expires": category.get("valid_until")},
        "category_claimed": CATEGORIES.get(category.get("category")),
        "forged_documents": bool(doctor.get("forges_documents") or shown.get("fake_document_type_list")),
        "education": _educations(ctx),
        "document_types": sorted({_text((d.get("doc_type") or {}).get("name")) for d in docs if d.get("doc_type")}),
        "hidden_documents": sum(1 for d in docs if d.get("hide")),
        "treats": _treats(ctx),
        "workplaces": workplaces,
        "reviews": _reviews(ctx),
        "rating_count": doctor.get("allrates") or None,
        "profile_updated": datetime.fromtimestamp(modified, timezone.utc).strftime("%d.%m.%Y") if modified else None,
    }


def looks_broken(doctors: List[Dict]) -> Optional[str]:
    """Анкеты пришли пустыми — значит, сайт изменился и разбор больше не работает. Такое сохранять нельзя."""
    if len(doctors) < 100:
        return f"собрано всего {len(doctors)} анкет"
    empty = sum(1 for d in doctors if not d.get("name") or not d.get("specialties"))
    if empty > len(doctors) * 0.1:
        return f"у {empty} из {len(doctors)} анкет нет имени или специальности"
    if not any(d.get("workplaces") for d in doctors):
        return "ни у одного врача не разобрано место работы"
    return None


def list_links(slug: str, opener: Callable, pause: float, max_pages: int) -> List[str]:
    links: List[str] = []
    for page in range(1, max_pages + 1):
        try:
            found = doctor_links(_get(LIST_URL.format(slug=slug, page=page), opener))
        except urllib.error.HTTPError as exc:
            if exc.code == 404:   # у специальности нет такого списка или страницы закончились
                break
            raise
        new = [l for l in found if l not in links]
        if not new:
            break
        links += new
        time.sleep(pause)
    return links


def crawl(opener: Callable = urllib.request.urlopen, pause: float = 1.0, max_pages: int = 40,
          known: Optional[Dict[str, Dict]] = None, slugs=LIST_SLUGS, workers: int = 1) -> List[Dict]:
    """known — уже скачанные анкеты по полному URL: их не запрашиваем повторно."""
    known = known or {}
    links: List[str] = []
    for slug in slugs:
        before = len(links)
        links += [l for l in list_links(slug, opener, pause, max_pages) if l not in links]
        print(f"  {slug}: +{len(links) - before} (всего {len(links)})", file=sys.stderr)

    def fetch(link: str) -> Optional[Dict]:
        if BASE + link in known:
            return known[BASE + link]
        try:
            return parse_profile(_get(BASE + link, opener), link)
        except Exception as exc:  # noqa: BLE001 — одна битая анкета не должна останавливать сбор
            print(f"  ! {link}: {exc}", file=sys.stderr)
            return None
        finally:
            time.sleep(pause)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        doctors = []
        for i, d in enumerate(pool.map(fetch, links), 1):
            if d:
                doctors.append(d)
            if i % 100 == 0:
                print(f"  просмотрено {i}/{len(links)}", file=sys.stderr)
    return doctors


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pause", type=float, default=1.0, help="пауза между запросами, сек")
    ap.add_argument("--workers", type=int, default=2, help="сколько анкет качать одновременно")
    ap.add_argument("--reuse", action="store_true", help="не скачивать заново анкеты из data/ydoc_doctors.json")
    args = ap.parse_args(argv)
    known = {}
    if args.reuse and OUT.exists():
        known = {d["url"]: d for d in json.loads(OUT.read_text(encoding="utf-8"))["doctors"]}
    doctors = crawl(pause=args.pause, known=known, workers=args.workers)
    problem = looks_broken(doctors)
    if problem:
        print(f"Не сохраняю: {problem}. Похоже, YDoc изменил страницы; прежняя база оставлена как есть.", file=sys.stderr)
        return 1
    OUT.write_text(json.dumps({"meta": {"source": "https://ydoc.kg/bishkek/ (списки по специальностям стоматологии)",
                                        "fetched": date.today().isoformat(), "doctors": len(doctors)},
                               "doctors": doctors}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Собрано {len(doctors)} анкет → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
