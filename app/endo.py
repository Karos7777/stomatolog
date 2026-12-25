"""Пульпит и лечение каналов: случаи пациента, разбор прайсов клиник и советы с источниками.

Прайс — это слова клиники («заявлено»), но слова конкретные: если отдельной строкой стоят раббердам, извлечение обломка
инструмента или распломбировка канала, то этим там занимаются. Прайсы собирает tools/crawl_ydoc_prices.py.
"""
import re
from statistics import median
from typing import Dict, List, Optional

# ------------------------------------------------------------------ откуда взяты медицинские утверждения (PubMed, NHS)
SOURCES: Dict[str, Dict] = {
    "burry2016": {"title": "Burry et al., 2016: 487 тыс. зубов, эндодонтисты и остальные врачи",
                  "url": "https://doi.org/10.1016/j.joen.2016.02.008"},
    "lin2014": {"title": "Lin et al., 2014: 517 тыс. зубов, лечение с раббердамом и без",
                "url": "https://doi.org/10.1016/j.joen.2014.07.007"},
    "karabucak2016": {"title": "Karabucak et al., 2016: пропущенные каналы на КТ",
                      "url": "https://doi.org/10.1016/j.joen.2015.12.026"},
    "das2015": {"title": "Das et al., 2015: поиск четвёртого канала с микроскопом",
                "url": "https://doi.org/10.4103/0976-237X.149296"},
    "ng2011a": {"title": "Ng et al., 2011, часть 1: от чего зависит заживление",
                "url": "https://doi.org/10.1111/j.1365-2591.2011.01872.x"},
    "ng2011b": {"title": "Ng et al., 2011, часть 2: от чего зависит, сохранится ли зуб",
                "url": "https://doi.org/10.1111/j.1365-2591.2011.01873.x"},
    "ese2023": {"title": "Европейское общество эндодонтологии, 2023: клинические рекомендации",
                "url": "https://doi.org/10.1111/iej.13974"},
    "alhajeri2026": {"title": "Alhajeri et al., 2026: обзор 5 испытаний, пульпотомия и лечение каналов",
                     "url": "https://doi.org/10.7759/cureus.114339"},
    "chen2014": {"title": "Chen, Sung, 2014: некроз десны и кости после мышьяковистой пасты",
                 "url": "https://doi.org/10.1016/j.jfma.2012.07.023"},
    "schwandt2003": {"title": "Schwandt, Gound, 2003: резорцин-формалиновый метод",
                     "url": "https://doi.org/10.1097/00004770-200307000-00002"},
    "cochrane2019": {"title": "Cochrane, 2019: антибиотики при пульпите",
                     "url": "https://doi.org/10.1002/14651858.CD004969.pub5"},
    "nhs": {"title": "NHS: зубная боль, когда нужна срочная помощь", "url": "https://www.nhs.uk/symptoms/toothache/"},
}

GUIDE = {
    "see": [
        {"text": "Раббердам (он же коффердам): резиновая завеса на зубе, её видно сразу. С ней риск потерять зуб был на 19% ниже.",
         "source": "lin2014"},
        {"text": "Снимок до лечения и сразу после пломбирования. Пломбировка должна доходить почти до верхушки корня, но не выходить за неё.",
         "source": "ng2011a"},
        {"text": "Микроскоп, особенно на верхних жевательных зубах: с ним четвёртый канал нашли в 54% зубов, без него в 36%.",
         "source": "das2015"},
        {"text": "Постоянная пломба или коронка после каналов, а не временная на месяцы: с ней зуб сохраняется чаще.",
         "source": "ng2011b"},
    ],
    "stop": [
        {"text": "Кладут мышьяк, «чтобы убить нерв». Показаний для него в современной стоматологии нет.", "source": "chen2014"},
        {"text": "Заливают каналы резорцин-формалином (красная масса). Она твердеет как кирпич, и перелечить зуб потом трудно.",
         "source": "schwandt2003"},
        {"text": "Вместо лечения выписывают только антибиотик. Нет доказательств, что он снимает боль при пульпите.",
         "source": "cochrane2019"},
    ],
    "emergency": {"text": "Не ждите стоматолога, вызывайте скорую (103), если отекли шея или область глаза либо из-за отёка трудно "
                          "дышать, глотать или говорить.", "source": "nhs"},
    "diagnosis": "Точно ли это пульпит, скажет только врач: по осмотру, пробе на холод и снимку.",
}

# ------------------------------------------------------------------ случаи пациента
# general/narrow — баллы «просто стоматологу» и стоматологу, который в основном занимается другим (у эндодонтиста 30);
# features — насколько важны признаки из прайса и списка услуг клиники относительно друг друга; lines — какие строки
# прайса показать.
CASES: Dict[str, Dict] = {
    "any": {"label": "Не знаю, какой случай", "general": 12, "narrow": 6,
            "features": {"canals": 2, "microscope": 5, "rubber_dam": 4, "ct": 1, "retreat": 1},
            "lines": ("whole", "steps"), "hint": None, "sources": []},
    "molar": {"label": "Жевательный зуб", "general": 8, "narrow": 4,
              "features": {"canals": 2, "microscope": 6, "rubber_dam": 4, "ct": 2, "retreat": 1},
              "lines": ("whole", "steps"), "canals": (3, 4),
              "hint": "Каналов здесь 3–4, и их пропускают: на верхних жевательных зубах в 40% вылеченных. Через 10 лет зубов, "
                      "которые лечили эндодонтисты, сохранилось на 5% больше.",
              "sources": ["karabucak2016", "burry2016"]},
    "front": {"label": "Передний зуб", "general": 15, "narrow": 8,
              "features": {"canals": 2, "microscope": 3, "rubber_dam": 4, "ct": 1},
              "lines": ("whole", "steps"), "canals": (1,),
              "hint": "Обычно один канал. Разница между эндодонтистом и общим стоматологом здесь меньше, чем на жевательных зубах.",
              "sources": ["burry2016"]},
    "retreat": {"label": "Уже лечили, болит снова", "general": 5, "narrow": 2,
                "features": {"retreat": 4, "instrument": 3, "microscope": 5, "ct": 3, "rubber_dam": 3},
                "lines": ("retreat", "instrument"),
                "hint": "Самый трудный случай, но шансы хорошие: корень заживал в 80% случаев против 83% при первом лечении. "
                        "До начала нужен снимок КТ: он показывает пропущенные каналы.",
                "sources": ["ng2011a", "karabucak2016"]},
    "acute": {"label": "Болит прямо сейчас", "general": 15, "narrow": 8,
              "features": {"round_the_clock": 8, "canals": 2, "microscope": 1, "rubber_dam": 2},
              "lines": ("whole", "steps"),
              "hint": "Главное сейчас снять боль. Кто из врачей принимает сегодня, по анкетам не видно, поэтому сначала позвоните. "
                      "Ночью откройте «Болит прямо сейчас» → «Клиники»: там только круглосуточные.",
              "sources": []},
    "save": {"label": "Хочу сохранить нерв", "general": 10, "narrow": 5,
             "features": {"vital": 6, "mta": 3, "microscope": 3, "rubber_dam": 4, "canals": 1},
             "lines": ("vital", "mta"),
             "hint": "Иногда убирают только часть нерва (пульпотомия): в пяти испытаниях результат был сопоставим с лечением каналов. "
                     "Подходит не каждому зубу, это решает врач, когда его откроет.",
             "sources": ["alhajeri2026", "ese2023"]},
    "kid": {"label": "Молочный зуб у ребёнка", "general": None, "narrow": None,
            "features": {"kid_canals": 6, "rubber_dam": 3, "sedation": 2},
            "lines": ("kid_canals",),
            "hint": "Молочные зубы лечат иначе, чем постоянные, поэтому здесь только детские стоматологи.", "sources": []},
}
DEFAULT_CASE = "any"
FEATURES_CAP = 8        # врач важнее клиники: всё, что клиника пишет о себе, вместе даёт не больше 8 баллов

ARSENIC_PENALTY = 5     # мышьяк в прайсе: показаний для него в современной стоматологии нет (chen2014)

FEATURE_TEXT = {
    "canals": "лечит пульпит и каналы", "microscope": "лечение под микроскопом", "rubber_dam": "раббердам",
    "retreat": "перелечивание каналов", "instrument": "извлечение обломков из канала", "ct": "КТ зубов",
    "vital": "лечение с сохранением нерва", "mta": "материал МТА", "kid_canals": "пульпит молочных зубов", "sedation": "седация",
    "round_the_clock": "круглосуточно",
}

# ------------------------------------------------------------------ курсы врача
# Конгресс «Эстетика, эндодонтия и имплантация» — это доклады, а не обучение; «постэндодонтическое лечение» — про коронки.
_COURSE = re.compile(r"(?<!пост)эндодонт|корнев\w*\s+канал|обтурац\w*\s+канал|пульпит|ретритмент|микроскоп", re.I)
_NOT_COURSE = re.compile(r"конгресс|симпозиум|выставк", re.I)


def endo_courses(education: List[Dict]) -> List[Dict]:
    """Обучение после вуза именно лечению каналов, новое сверху. Многие такие врачи «эндодонтистами» себя не называют."""
    found = {}
    for e in education:
        name = " ".join((e.get("specialty") or "").split())
        if name and not (e.get("kind") or "").lower().startswith("базовое") and _COURSE.search(name) and not _NOT_COURSE.search(name):
            found.setdefault(name.lower(), e)
    return sorted(found.values(), key=lambda e: -(e.get("year") or 0))


def course_title(education: Dict, limit: int = 80) -> str:
    """«Семинар «Простая эндодонтия», г. Бишкек» → «Простая эндодонтия», 2017."""
    name = " ".join(education["specialty"].split())
    inner = re.search(r"«\s*([^«»]+?)\s*»", name)
    title = inner.group(1) if inner and _COURSE.search(inner.group(1)) else name.replace("«", "").replace("»", "")
    title = title.replace(" ,", ",").strip(" .,")
    if len(title) > limit:
        title = title[:limit].rsplit(" ", 1)[0].rstrip(" .,") + "…"
    return f"«{title}»" + (f", {education['year']}" if education.get("year") else "")


# ------------------------------------------------------------------ разбор прайса
_KID = re.compile(r"молочн|временн\w*\s+(?:разрушенн\w*\s+)?зуб|детск|ребен|несформир", re.I)
_KID_GROUP = re.compile(r"детск|молочн|ребен", re.I)
_NOT_ENDO = re.compile(r"^(?:\d+\.\s*)?удален\w*\s+(?!.*(?:инородн|инструмент|облом|фрагмент))|отбелив|вкладк|биомикроскоп", re.I)
_WORDS = r"{w}\s*-?\s*(?:канал|корн)|{f}\s+(?:корнев\w+\s+)?канал"
_CANAL_WORDS = tuple((re.compile(_WORDS.format(w=w, f=f), re.I), n) for w, f, n in (
    ("одно", "од(?:ин|ного)", 1), ("двух?", "дв(?:а|ух)", 2), ("тр[её]х", "тр(?:и|[её]х)", 3), ("четыр[её]х", "четыр(?:е|[её]х)", 4)))
_CANAL_NUMBER = re.compile(r"(?<!\d)([1-5])\s*-?\s*(?:х|ух|го|но|й|ый|м|мя|ех)?\s*-?\s*(?:канал|корн)", re.I)
_CANAL_RANGE = re.compile(r"[1-5]\s*[-–и]\s*[1-5]\s*(?:канал|корн)|более|свыше|кажд|дополнит", re.I)
_FEATURES = {
    "rubber_dam": re.compile(r"раббердам|рабердам|коффердам|кофердам", re.I),
    "microscope": re.compile(r"микроскоп", re.I),
    "retreat": re.compile(r"перелеч|распломб|ретритмент|ре-?эндо|re-?endo|повторн\w*\s+(?:эндодонт|лечение\s+канал)"
                          r"|извлеч\w*\s+штифт", re.I),
    "instrument": re.compile(r"(?:извлеч|удален)\w*\s+(?:\S+\s+){0,3}(?:инструмент|инородн|облом|фрагмент)", re.I),
    "ct": re.compile(r"(?<![а-я])кт(?![а-я])|(?<!пан)томограф|3d", re.I),
    "vital": re.compile(r"биологическ|витальн|пульпотоми|сохранени\w*\s+(?:пульп|нерв)|прям\w*\s+покрыт|покрыти\w*\s+пульп", re.I),
    "mta": re.compile(r"(?<![а-яa-z])(?:мта|mta)(?![а-яa-z])|biodentin|биодентин", re.I),
}
_CANAL = re.compile(r"пульпит|периодонтит|эндодонт|эндолечен|канал|депульп", re.I)
# Этап, а не лечение целиком: такие цены складываются, сравнивать их с ценой «под ключ» нельзя.
_STEP = re.compile(r"обработ|пломбир|пломба|закрыт|форез|чистк|промыв|штифт|прокладк|паст|препарат|ca\(oh\)|са\(он\)|1-е посещ"
                   r"|экстренн|восстановлен|реставрац|микроскоп|(?:мта|mta)|наконечник|локатор|прохожд|исследован", re.I)
# …но «удаление пульпы, обработка и пломбирование каналов» одной строкой — это лечение целиком.
_ALL_STEPS = re.compile(r"(?:депульп|экс?тирпац|эксс?тирпац).*пломбир", re.I | re.S)
_ARSENIC = re.compile(r"мыш[ьъ]як", re.I)


def canals_in(name: str) -> Optional[int]:
    """Сколько каналов (или корней) в строке прайса: «Пульпит 3-канальный» → 3. Диапазоны вроде «1-2 канала» → None."""
    if _CANAL_RANGE.search(name):
        return None
    for rx, n in _CANAL_WORDS:
        if rx.search(name):
            return n
    m = _CANAL_NUMBER.search(name)
    return int(m.group(1)) if m else None


def classify(name: str, group: Optional[str] = None) -> List[str]:
    """Признаки одной строки прайса. whole — лечение каналов целиком, steps — отдельный этап. Раздел прайса тоже важен:
    «Пульпит 4500» в детском прайсе — цена за молочный зуб."""
    group = group or ""
    if _NOT_ENDO.search(name):
        return []
    found = [k for k, rx in _FEATURES.items() if rx.search(name)]
    if _ARSENIC.search(name):
        return ["arsenic"]
    if _KID.search(name) or (_KID_GROUP.search(group) and "постоянн" not in name.lower()):
        found = [k for k in found if k not in ("retreat", "instrument", "vital", "mta")]
        return found + (["kid_canals"] if _CANAL.search(name) else [])
    if "вторичн" in group.lower() and "retreat" not in found:
        found.append("retreat")
    if _CANAL.search(name) and not {"retreat", "instrument", "vital"} & set(found):
        found.append("steps" if _STEP.search(name) and not _ALL_STEPS.search(name) else "whole")
    return found


def read_prices(clinic: Dict) -> Dict:
    """Прайс клиники из data/ydoc_prices.json → признаки и строки по темам."""
    features: Dict[str, List[Dict]] = {}
    kids = " детский" if _KID_GROUP.search(clinic.get("name") or "") else ""       # «Первая детская стоматология»
    for item in clinic.get("items", []):
        row = {"name": item["name"], "group": item.get("group"), "price": item.get("price"), "canals": canals_in(item["name"])}
        for key in classify(item["name"], (item.get("group") or "") + kids):
            features.setdefault(key, []).append(row)
            if key in ("whole", "steps"):
                features.setdefault("canals", []).append(row)
    return {"lpu_id": clinic["lpu_id"], "name": clinic["name"], "url": clinic["url"], "updated": clinic.get("updated"),
            "round_the_clock": bool(clinic.get("round_the_clock")),
            "features": features}


def _short(name: str, limit: int = 90) -> str:
    """«ДВУХКАНАЛЬНЫЙ ЗУБ (УДАЛЕНИЕ ПОРАЖЁННЫХ ТКАНЕЙ …)» → «Двухканальный зуб»: пояснение в скобках не нужно."""
    name = re.sub(r"^\d+\.\s*", "", name)
    if len(name) > limit:
        name = name.split("(")[0].strip() if 8 < name.find("(") < limit else name[:limit].rsplit(" ", 1)[0] + "…"
    return name.capitalize() if name.isupper() else name


def price_lines(price: Optional[Dict], case: str, limit: int = 4) -> Optional[Dict]:
    """Строки прайса, которые относятся к случаю пациента, и доплаты за микроскоп и раббердам. None — таких строк нет."""
    if not price:
        return None
    prof, features = CASES[case], price["features"]
    rows: List[Dict] = []
    for key in prof["lines"]:
        rows += [r for r in features.get(key, []) if r["price"]]
        if rows and key == "whole":
            break                          # есть цена за лечение целиком — этапы только запутают
    wanted = prof.get("canals")
    if wanted:
        rows = [r for r in rows if r["canals"] in wanted] or [r for r in rows if r["canals"] is None] or rows
    rows = list({(r["name"], r["price"]): r for r in rows}.values())
    # сначала строки прямо про пульпит и перелечивание, отдельные этапы в конце; внутри — по числу каналов и цене
    rows.sort(key=lambda r: (bool(_STEP.search(r["name"])), not re.search("пульпит|перелеч", r["name"], re.I),
                             r["canals"] or 9, r["price"]))
    if not rows:
        return None
    lines = rows[:limit]
    for key in ("microscope", "rubber_dam"):
        extra = next((r for r in features.get(key, []) if r["price"] and r not in lines and not r["canals"]), None)
        if extra:
            lines = lines + [extra]
    return {"clinic": price["name"], "url": price["url"], "updated": price["updated"], "more": max(0, len(rows) - limit),
            "lines": [{"name": _short(r["name"]) + (f" (раздел «{r['group']}»)" if "консультац" in (r["group"] or "").lower() else ""),
                       "price": r["price"]} for r in lines]}


def market(prices: Dict[int, Dict]) -> Dict:
    """Сколько стоит лечение каналов взрослого зуба по городу. Берём только цены за лечение целиком с понятным числом
    каналов: от каждой клиники одно число (медиана её строк), по городу — медиана и разброс."""
    by_canals: Dict[int, List[int]] = {}
    clinics = set()
    for lpu, price in prices.items():
        own: Dict[int, List[int]] = {}
        for r in price["features"].get("whole", []):
            if r["price"] and r["canals"]:
                own.setdefault(r["canals"], []).append(r["price"])
        for n, values in own.items():
            by_canals.setdefault(n, []).append(round(median(values)))
            clinics.add(lpu)
    return {"clinics": len(clinics), "rows": [{"canals": n, "min": min(v), "max": max(v), "median": round(median(v), -2), "count": len(v)}
                                              for n, v in sorted(by_canals.items())]}


def guide_for(case: str) -> Dict:
    """Советы для страницы: к каждому медицинскому утверждению приложен источник."""
    prof = CASES[case]

    def cite(item):
        return {"text": item["text"], "source": SOURCES[item["source"]]}
    return {"hint": prof["hint"], "hint_sources": [SOURCES[k] for k in prof["sources"]],
            "see": [cite(i) for i in GUIDE["see"]], "stop": [cite(i) for i in GUIDE["stop"]],
            "emergency": cite(GUIDE["emergency"]), "diagnosis": GUIDE["diagnosis"]}
