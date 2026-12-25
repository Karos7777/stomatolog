"""Подбор врача под задачу. Врач важнее клиники, поэтому ранжируем людей, а клинику учитываем только как условия работы.

Каждая причина честно помечена, откуда она известна:
  «подтверждено» — YDoc сверил документ, запись есть в реестре Минздрава или отзыв подтверждён записью на приём;
  «заявлено»     — врач или клиника сами так пишут (анкета, список услуг в 2ГИС);
  «нет данных»   — этого мы не знаем; в баллы такое не идёт, но показывается, чтобы было понятно, что спросить.

Оценка — это соответствие задаче по бумагам, а не качество лечения: как врач работает руками (коффердам, снимки,
микроскоп в кабинете), видно только на приёме.
"""
from typing import Dict, List, Optional, Tuple

from app.endo import ARSENIC_PENALTY, CASES, DEFAULT_CASE, FEATURE_TEXT, FEATURES_CAP, GUIDE, course_title, endo_courses, price_lines

SCORE_PARTS = {"relevance": 30, "training": 15, "verification": 15, "experience": 10, "feedback": 10, "setting": 12}
# Для каналов данных больше: что врач сам указал в «Профиле лечения», что пишут пациенты, что стоит в прайсе клиники.
ENDO_PARTS = {**SCORE_PARTS, "practice": 20, "setting": 6 + FEATURES_CAP}

POSTGRAD = ("ординатур", "интернатур", "переподготовк", "повышение квалификации", "стажировк", "докторантур",
            "аспирантур", "курс")

# core — специальность в анкете, прямо про задачу; strong/related — слова в названии ординатуры или курса;
# equipment — слова в списке услуг клиники (2ГИС); general — подойдёт ли «просто стоматолог»;
# adult_only — детских стоматологов для этой задачи не берём.
NEEDS: Dict[str, Dict] = {
    "endo": {"label": "Пульпит и каналы", "core": ("эндодонт",), "general": True, "adult_only": True,
             "strong": (), "related": ("терапевт", "общей практики"),
             "equipment": ("микроскоп",), "equipment_label": "микроскоп", "cases": CASES,
             "specialty_label": "эндодонтист", "tips": [t["text"] for t in GUIDE["see"]]},
    "caries": {"label": "Лечение кариеса", "core": ("терапевт",), "general": True, "adult_only": True,
               "strong": ("терапевт",), "related": ("общей практики",), "equipment": ("микроскоп",),
               "equipment_label": "микроскоп", "specialty_label": "стоматолог-терапевт"},
    "emergency": {"label": "Срочная помощь", "core": ("терапевт", "хирург"), "general": True, "adult_only": True,
                  "strong": ("терапевт", "хирург"), "related": ("общей практики",), "equipment": (),
                  "specialty_label": "терапевт или хирург"},
    "implant": {"label": "Имплантация", "core": ("имплантолог",), "also": ("хирург", "челюстно"), "general": False,
                "adult_only": True, "strong": ("имплант",), "related": ("хирург", "челюстно"),
                "equipment": ("кт зубов", "клкт", "компьютерная томограф"), "equipment_label": "КТ",
                "specialty_label": "имплантолог"},
    "extraction": {"label": "Удаление зубов", "core": ("хирург", "челюстно"), "general": True, "adult_only": True,
                   "strong": ("хирург", "челюстно"), "related": (), "equipment": ("кт зубов", "клкт", "оптг"),
                   "equipment_label": "КТ или панорамный снимок", "specialty_label": "хирург"},
    "ortho": {"label": "Брекеты, элайнеры", "core": ("ортодонт",), "general": False, "adult_only": False,
              "strong": ("ортодонт",), "related": (), "equipment": ("цифровая", "3d"),
              "equipment_label": "цифровая диагностика", "specialty_label": "ортодонт"},
    "kids": {"label": "Детская стоматология", "core": ("детск",), "general": False, "adult_only": False,
             "strong": ("детск", "педиатр"), "related": (), "equipment": ("седация для детей",),
             "equipment_label": "седация для детей", "specialty_label": "детский стоматолог"},
    "prosthetics": {"label": "Коронки, протезы, виниры", "core": ("ортопед",), "general": False, "adult_only": True,
                    "strong": ("ортопед", "протез"), "related": (), "equipment": ("цифровая", "cad"),
                    "equipment_label": "цифровое моделирование", "specialty_label": "ортопед"},
    "hygiene": {"label": "Чистка и гигиена", "core": ("гигиенист", "пародонт"), "general": True, "adult_only": False,
                "strong": ("гигиен", "пародонт"), "related": (), "equipment": (),
                "specialty_label": "гигиенист или пародонтолог"},
    "sedation": {"label": "Лечение во сне", "core": ("анестезиолог",), "general": False, "adult_only": False,
                 "strong": ("анестезиолог",), "related": (), "equipment": ("седац", "наркоз", "во сне"),
                 "equipment_label": "седация или наркоз", "specialty_label": "анестезиолог"},
    "maxillofacial": {"label": "Челюстно-лицевая хирургия", "core": ("челюстно",), "general": False, "adult_only": False,
                      "strong": ("челюстно", "ортогнат"), "related": ("хирург",), "equipment": (),
                      "specialty_label": "челюстно-лицевой хирург"},
}

LICENSE_FOUND = {"verified", "probable", "state"}
LICENSE_PARTLY = {"address_match", "doctor_license"}
CLAIMED, CONFIRMED, UNKNOWN = "заявлено", "подтверждено", "нет данных"


DENTAL_WORDS = ("стоматолог", "ортодонт", "челюстно", "пародонт", "гнатолог")


def _has(text: str, words) -> bool:
    return any(w in text for w in words)


def years(n: int) -> str:
    """1 год, 2 года, 5 лет."""
    if n % 10 == 1 and n % 100 != 11:
        return f"{n} год"
    return f"{n} года" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else f"{n} лет"


def _reason(sign: str, text: str, basis: str, points: float = 0) -> Dict:
    return {"sign": sign, "text": text, "basis": basis, "points": round(points, 1)}


def _clinic_view(row: Dict) -> Dict:
    c = row["clinic"]
    return {"id": c.id, "name": c.name, "address": c.address, "license": c.license.status,
            "unlicensed": bool(c.license.unlicensed_at_address), "rating": row["score"]["rating"],
            "volume": row["score"]["volume"], "trust": row["score"]["trust_index"]}


def parts_for(need: str) -> Dict[str, int]:
    return ENDO_PARTS if NEEDS[need].get("cases") else SCORE_PARTS


def _workplaces(doctor: Dict, rows_by_id: Dict[str, Dict], prices: Dict[int, Dict]) -> List[Tuple[Optional[Dict], Optional[Dict]]]:
    """Места работы врача: (клиника из 2ГИС, прайс с YDoc). Одного из двух может не быть."""
    out, seen = [], set()
    for link in doctor.get("clinics", []):
        if link["clinic_id"] in rows_by_id:
            seen.add(link.get("lpu_id"))
            out.append((rows_by_id[link["clinic_id"]], prices.get(link.get("lpu_id"))))
    for w in doctor.get("workplaces", []):
        if w.get("lpu_id") not in seen and prices.get(w.get("lpu_id")):
            out.append((None, prices[w["lpu_id"]]))
    return out


def _clinic_features(row: Optional[Dict], price: Optional[Dict]) -> Dict[str, str]:
    """Что клиника пишет о себе: признак → откуда это известно."""
    found = {k: "в прайсе" for k in (price or {}).get("features", {})}
    if price and price["round_the_clock"]:
        found["round_the_clock"] = "на YDoc"
    if row:
        services = " ".join(row["clinic"].services).lower()
        for key, words in (("microscope", ("микроскоп",)), ("ct", ("кт зубов", "клкт", "компьютерная томограф")),
                           ("sedation", ("седац", "во сне", "наркоз"))):
            if key not in found and _has(services, words):
                found[key] = "в 2ГИС"
        if row["clinic"].is_24_7:
            found["round_the_clock"] = "в 2ГИС"
    return found


def _endo_setting(row: Optional[Dict], price: Optional[Dict], case: Dict) -> Tuple[float, List[Dict], Dict[str, str]]:
    found = _clinic_features(row, price)
    reasons, points = [], 0.0
    total = sum(case["features"].values())
    groups: Dict[str, List[Tuple[str, float]]] = {}
    for key, value in sorted(case["features"].items(), key=lambda kv: -kv[1]):
        if key in found:
            add = value * FEATURES_CAP / total
            points += add
            groups.setdefault(found[key], []).append((FEATURE_TEXT[key], add))
    for where, items in groups.items():
        reasons.append(_reason("+", f"Клиника пишет {where}: " + ", ".join(t for t, _ in items), CLAIMED,
                               sum(p for _, p in items)))
    if "arsenic" in found:
        points -= ARSENIC_PENALTY
        line = price["features"]["arsenic"][0]
        reasons.append(_reason("-", f"В прайсе клиники есть мышьяк: «{line['name']}». Показаний для него сегодня нет, "
                                    "он может повредить десну и кость", CLAIMED, -ARSENIC_PENALTY))
    missing = [FEATURE_TEXT[k] for k, v in case["features"].items() if v >= 3 and k not in found]
    if missing:
        reasons.append(_reason("?", "Клиника нигде не пишет: " + ", ".join(missing), UNKNOWN))
    return points, reasons, found


def _endo_practice(doctor: Dict, case_key: str) -> Tuple[float, List[Dict]]:
    """Лечит ли этот врач каналы на самом деле: «Профиль лечения» и отзывы пациентов именно о нём."""
    reasons, points = [], 0.0
    treats = [t for t in doctor.get("treats", []) if _has(t["name"].lower(), ("пульпит", "периодонтит"))]
    if treats:
        share = sum(t["share"] for t in treats)
        add = 8 if share >= 20 else 5
        points += add
        reasons.append(_reason("+", "Указал в профиле лечения: " + ", ".join(f"{t['name'].lower()} {t['share']}%" for t in treats)
                               + " приёма", CLAIMED, add))
    about = doctor["reviews"].get("topics") or {}
    for topic, text, one, many in (("endo", "Пациенты пишут, что врач лечил им каналы", 7, 10),
                                   ("microscope", "Пациенты пишут, что врач работал с микроскопом", 6, 8),
                                   ("rubber_dam", "Пациенты пишут, что врач ставил раббердам", 6, 8)):
        t = about.get(topic) or {}
        n = t.get("count", 0) if topic == "endo" else t.get("here", 0)    # микроскоп в другой стране не поможет
        if not n:
            continue
        sure = min(t["confirmed"], n)
        add = (many if n >= 2 else one) * (1 if sure else 0.6)
        points += add
        tail = f"отзывов: {n}, визит подтверждён: {sure}" if sure else f"отзывов: {n}, визит YDoc не подтверждал"
        reasons.append(_reason("+", f"{text} ({tail})", CONFIRMED if sure else CLAIMED, add))
    if not reasons:
        reasons.append(_reason("?", "Ни анкета, ни отзывы не говорят, как часто врач лечит каналы", UNKNOWN))
    return min(points, ENDO_PARTS["practice"]), reasons


def best_clinic(doctor: Dict, rows_by_id: Dict[str, Dict]) -> Optional[Dict]:
    """Место работы врача с лучшей репутацией: условия приёма у него смотрим по этой клинике."""
    rows = [rows_by_id[l["clinic_id"]] for l in doctor.get("clinics", []) if l["clinic_id"] in rows_by_id]
    return max(rows, key=lambda r: r["score"]["trust_index"] or 0, default=None)


def score_doctor(doctor: Dict, need: str, rows_by_id: Dict[str, Dict], case: Optional[str] = None,
                 prices: Optional[Dict[int, Dict]] = None) -> Optional[Dict]:
    """None — врач для этой задачи не подходит вовсе (например, детский стоматолог для взрослого лечения каналов).

    case — случай пациента из prof["cases"] (сейчас только у пульпита), prices — прайсы клиник по lpu_id."""
    prof = NEEDS[need]
    endo = prof["cases"][case or DEFAULT_CASE] if prof.get("cases") else None
    kid = bool(endo) and case == "kid"
    if kid:
        prof = {**prof, "core": ("детский стоматолог",), "general": False, "adult_only": False,
                "strong": ("детск", "педиатр", "у детей", "у подростков")}
    specs = [s.lower() for s in doctor["specialties"]]
    if not _has(" ".join(specs), DENTAL_WORDS):
        return None          # «Пластический хирург», «Остеопат» попадают в списки YDoc, но стоматологами не являются
    pediatric_only = bool(specs) and all("детск" in s for s in specs)
    if prof["adult_only"] and pediatric_only:
        return None
    if kid and "детский стоматолог" not in specs:
        return None          # детский ортодонт или хирург молочный пульпит не лечит

    reasons: List[Dict] = []
    limits = parts_for(need)
    parts = {k: 0.0 for k in limits}

    # --- 1. Профиль: что указано в анкете ---
    core = [s for s in doctor["specialties"] if _has(s.lower(), prof["core"])]
    also = [s for s in doctor["specialties"] if _has(s.lower(), prof.get("also", ())) and s not in core]
    plain = any(s in ("стоматолог", "стоматолог-терапевт") or "терапевт" in s for s in specs)
    courses = endo_courses(doctor["education"]) if endo and not kid else []
    if core:
        parts["relevance"] = 30
        reasons.append(_reason("+", f"В анкете указано: {', '.join(c.lower() for c in core)}", CLAIMED, 30))
        fit = "profile"
    elif also:
        parts["relevance"] = 20
        reasons.append(_reason("+", f"Смежная специальность: {', '.join(a.lower() for a in also)}", CLAIMED, 20))
        fit = "profile"
    elif courses and prof["general"] and plain:
        # «Эндодонтист» в анкете — самоназвание. Врач с несколькими курсами по каналам может себя так и не назвать.
        surgeon = any(_has(s, ("хирург", "имплантолог", "ортопед", "ортодонт")) for s in specs)
        parts["relevance"] = max(endo["narrow" if surgeon else "general"], (22 if len(courses) > 1 else 17) - (4 if surgeon else 0))
        reasons.append(_reason("+", "Эндодонтистом себя не называет, но в анкете есть курсы по эндодонтии", CLAIMED, parts["relevance"]))
        fit = "trained"
    elif prof["general"] and plain:
        narrow = [s for s in doctor["specialties"] if s.lower() != "стоматолог" and "терапевт" not in s.lower()]
        parts["relevance"] = (endo["narrow"] if narrow else endo["general"]) if endo else (6 if narrow else 12)
        reasons.append(_reason("?", "Специальность по этой теме в анкете не указана: общий стоматолог"
                               + (f" (занимается также: {', '.join(n.lower() for n in narrow)})" if narrow else ""),
                               CLAIMED, parts["relevance"]))
        fit = "general"
    else:
        return None

    # --- 2. Обучение по теме ---
    post = [e for e in doctor["education"] if _has((e.get("kind") or "").lower(), POSTGRAD)]
    strong = courses or [e for e in post if _has(f"{e.get('specialty') or ''} {e.get('institution') or ''}".lower(), prof["strong"])]
    related = [e for e in post if e not in strong
               and _has(f"{e.get('specialty') or ''} {e.get('kind') or ''}".lower(), prof["related"])]

    def edu_text(e):
        return f"{(e.get('kind') or 'Обучение').lower()}: {e.get('institution') or '—'}" \
               f"{', ' + str(e['year']) if e.get('year') else ''}{' — ' + e['specialty'] if e.get('specialty') else ''}"

    if courses:
        long = any(not (e.get("kind") or "").lower().startswith("курс") for e in courses)      # ординатура, переподготовка
        parts["training"] = 15 if long or len(courses) > 1 else 10
        reasons.append(_reason("+", f"Учёба именно по каналам ({len(courses)}): " + "; ".join(map(course_title, courses[:3]))
                               + (f" и ещё {len(courses) - 3}" if len(courses) > 3 else ""),
                               CONFIRMED if any(e["confirmed"] for e in courses) else CLAIMED, parts["training"]))
    elif strong:
        parts["training"] = 15
        reasons.append(_reason("+", "Учился именно по этой теме — " + edu_text(strong[0]),
                               CONFIRMED if strong[0]["confirmed"] else CLAIMED, 15))
    elif related:
        parts["training"] = 8
        reasons.append(_reason("+", "Учился по близкой программе — " + edu_text(related[0]),
                               CONFIRMED if related[0]["confirmed"] else CLAIMED, 8))
    elif prof["general"] or core:
        reasons.append(_reason("?", "В анкете нет обучения по этой теме" + (
            " (специальность указана, а подтверждающей учёбы нет)" if core else ""), UNKNOWN))

    if endo:
        parts["practice"], practice = _endo_practice(doctor, case)
        reasons += practice

    # --- 3. Проверенные документы ---
    base_ok = any(e["confirmed"] and (e.get("kind") or "").lower().startswith("базовое") for e in doctor["education"])
    topic_ok = any(e["confirmed"] for e in strong + related)
    other_post_ok = any(e["confirmed"] for e in post)
    if base_ok:
        parts["verification"] += 8
        reasons.append(_reason("+", "YDoc сверил диплом о высшем образовании", CONFIRMED, 8))
    if topic_ok:
        parts["verification"] += 7
        reasons.append(_reason("+", "YDoc сверил документ об обучении по этой теме", CONFIRMED, 7))
    elif other_post_ok:
        parts["verification"] += 4
        reasons.append(_reason("+", "YDoc сверил документ о послевузовском обучении", CONFIRMED, 4))
    if not base_ok:
        reasons.append(_reason("?", "Документы пока никто не сверил", UNKNOWN))
    if doctor.get("category_claimed") and not doctor.get("category_verified"):
        reasons.append(_reason("?", f"В анкете указана {doctor['category_claimed']}, документ не проверен", CLAIMED))
    if doctor["foreign"] and not doctor["foreign_verified"]:
        reasons.append(_reason("?", "Учёба за рубежом ("
                               + ", ".join(doctor["foreign_countries"]) + ") указана в анкете, документ не проверен", CLAIMED))

    # --- 4. Стаж ---
    exp = doctor["experience_years"]
    if exp:
        parts["experience"] = round(min(exp, 20) / 20 * 10, 1)
        reasons.append(_reason("+", f"Стаж {years(exp)}", CLAIMED, parts["experience"]))
    else:
        reasons.append(_reason("?", "Стаж не указан", UNKNOWN))

    # --- 5. Отзывы о враче на YDoc (подтверждённые записью весят полностью, остальные вполовину) ---
    rv = doctor["reviews"]
    if rv["count"]:
        moderated = rv.get("moderated", 0)
        weight = rv["verified"] + 0.6 * moderated + 0.5 * (rv["count"] - rv["verified"] - moderated)
        shrunk = ((rv["mean"] or 0) * weight + 4.6 * 4) / (weight + 4)
        parts["feedback"] = round(10 * max(0.0, min(1.0, (shrunk - 4.3) / 0.7)), 1)
        reasons.append(_reason("+" if parts["feedback"] >= 5 else "?",
                               "Отзывы о враче на YDoc: " + (f"{rv['mean']:.1f}★, " if rv["mean"] else "")
                               + f"{rv['count']} шт., визит подтверждён: {rv['verified']}"
                               + (f", о работе в другой стране: {rv['abroad']}" if rv.get("abroad") else ""),
                               CONFIRMED if rv["verified"] else CLAIMED, parts["feedback"]))
    else:
        reasons.append(_reason("?", "На YDoc отзывов о враче нет", UNKNOWN))

    # --- 6. Условия: клиника, где принимает ---
    clinic, price, cost = None, None, None
    equipment_found: List[str] = []
    if endo:
        # Врач может работать в нескольких местах: показываем то, где условия под этот случай лучше.
        options = [(_endo_setting(row, pr, endo), row, pr) for row, pr in _workplaces(doctor, rows_by_id, prices or {})]
        options.sort(key=lambda o: (-o[0][0], o[1] is None, -((o[1] or {}).get("score", {}).get("trust_index") or 0)))
        (points, setting, found), row, price = options[0] if options else ((0.0, [], {}), None, None)
        parts["setting"] += points
        reasons += setting
        equipment_found = ["microscope"] if "microscope" in found else []
        cost = price_lines(price, case or DEFAULT_CASE)
    else:
        row = best_clinic(doctor, rows_by_id)
    if row:
        clinic = _clinic_view(row)
        c = row["clinic"]
        if not endo:
            services = " ".join(c.services).lower()
            equipment_found = [w for w in prof["equipment"] if w in services]
            if equipment_found:
                parts["setting"] += 6
                reasons.append(_reason("+", f"Клиника указывает в услугах: {prof['equipment_label']}", CLAIMED, 6))
            elif prof["equipment"]:
                reasons.append(_reason("?", f"Клиника не указывает: {prof['equipment_label']}", UNKNOWN))
        if c.license.status in LICENSE_FOUND:
            parts["setting"] += 4
            reasons.append(_reason("+", "Лицензия клиники найдена в реестре Минздрава" if c.license.status != "state"
                                   else "Государственная поликлиника (лицензия частного реестра не нужна)", CONFIRMED, 4))
        elif c.license.status in LICENSE_PARTLY:
            parts["setting"] += 2
            reasons.append(_reason("?", "Лицензия по адресу есть, но оформлена не на клинику: уточните, чья она", CONFIRMED, 2))
        else:
            reasons.append(_reason("-", "Лицензии клиники нет в реестре Минздрава — спросите номер", CONFIRMED))
        if c.license.unlicensed_at_address:
            parts["setting"] -= 6
            reasons.append(_reason("-", "По адресу клиники Минздрав выявлял работу без лицензии", CONFIRMED, -6))
        if clinic["rating"] and clinic["rating"] >= 4.5 and (clinic["volume"] or 0) >= 30:
            parts["setting"] += 2
            reasons.append(_reason("+", f"Рейтинг клиники {clinic['rating']:.1f}★ по {clinic['volume']} оценкам на всех площадках", CLAIMED, 2))
    else:
        reasons.append(_reason("?", "Клинику в 2ГИС по анкете определить не удалось", UNKNOWN))

    # --- Штрафы ---
    penalty = 0.0
    for flag in doctor["red_flags"]:
        penalty += 25
        reasons.append(_reason("-", "Противоречие в анкете: " + flag, CONFIRMED, -25))
    for warning in doctor["warnings"]:
        if "без отдельной подготовки" in warning or "специальностей при стаже" in warning:
            reasons.append(_reason("?", warning, CLAIMED))

    raw = sum(parts.values()) - penalty
    score = round(max(0.0, raw) / sum(limits.values()) * 100)
    confirmed_any = base_ok or topic_ok
    if fit == "profile" and confirmed_any and rv["count"] >= 3:
        confidence = "высокая"
    elif fit in ("profile", "trained") or confirmed_any:
        confidence = "средняя"
    else:
        confidence = "низкая"
    return {
        "id": doctor["id"], "name": doctor["name"], "url": doctor["url"], "specialties": doctor["specialties"],
        "experience": exp, "score": score, "confidence": confidence, "fit": fit,
        "profile_match": bool(core or also), "trained": bool(courses), "equipment": bool(equipment_found),
        "documents_verified": doctor["documents_verified"], "foreign": doctor["foreign"],
        "foreign_countries": doctor["foreign_countries"],
        "reasons": sorted(reasons, key=lambda r: ({"+": 0, "-": 1, "?": 2}[r["sign"]], -abs(r["points"]))),
        "clinic": clinic, "other_clinics": [l["clinic_name"] for l in doctor.get("clinics", [])
                                            if not clinic or l["clinic_id"] != clinic["id"]],
        "reviews": rv, "updated": doctor["profile_updated"], "cost": cost,
        "workplace": price["name"] if price and not clinic else None,
    }


def rank_doctors(doctors: List[Dict], need: str, rows_by_id: Dict[str, Dict], only_profile: bool = False,
                 require_equipment: bool = False, verified_docs: bool = False, case: Optional[str] = None,
                 prices: Optional[Dict[int, Dict]] = None) -> List[Dict]:
    out = []
    for d in doctors:
        r = score_doctor(d, need, rows_by_id, case, prices)
        if not r:
            continue
        if only_profile and not (r["profile_match"] or r["trained"]):
            continue
        if require_equipment and not r["equipment"]:
            continue
        if verified_docs and not r["documents_verified"]:
            continue
        out.append(r)
    out.sort(key=lambda r: (-r["score"], r["name"] or ""))
    return out
