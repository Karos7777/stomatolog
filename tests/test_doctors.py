import json
from datetime import date

import pytest

from app.database import link_workplace
from app.models import Clinic
from app.verification.doctors import analyze_doctor, check_text, detect_country, summarize_reviews
from tools.crawl_ydoc import looks_broken, parse_profile, review_topics

TODAY = date(2026, 10, 1)


def ydoc_record(**kw):
    rec = {
        "url": "https://ydoc.kg/bishkek/vrach/1-test/", "name": "Тестов Тест Тестович",
        "specialties": ["Стоматолог", "Стоматолог-хирург", "Стоматолог-имплантолог", "Стоматолог-ортопед", "Детский стоматолог"],
        "experience_years": 4,
        "documents_verified": {"education": True, "category": False, "science": False},
        "document_types": ["Диплом о медицинском образовании"],
        "education": [
            {"institution": "Кыргызско-Российский Славянский университет", "year": 2022, "specialty": "Стоматология",
             "kind": "Базовое образование"},
            {"institution": "Кыргызско-Российский Славянский университет", "year": 2024,
             "specialty": "Стоматология общей практики", "kind": "Ординатура"}],
        "workplaces": [], "reviews": [{"id": "1", "date": "2026-09-18", "rating": 5, "verified": True}],
    }
    rec.update(kw)
    return rec


@pytest.mark.parametrize("text,code", [
    ("Кыргызско-Российский Славянский университет", "KG"), ("КГМА им. И.К. Ахунбаева", "KG"),
    ("Первый МГМУ им. И.М. Сеченова", "RU"), ("КазНМУ им. Асфендиярова", "KZ"),
    ("Hacettepe Üniversitesi", "TR"), ("Yonsei University, Seoul", "KR"), ("Неизвестный институт", None),
])
def test_detect_country(text, code):
    assert detect_country(text)[0] == code


def test_verified_doctor_with_unsupported_specialties():
    a = analyze_doctor(ydoc_record(), TODAY)
    assert a["documents_verified"] and a["graduation_year"] == 2022 and not a["foreign"]
    assert a["education"][0]["confirmed"] and a["education"][0]["evidence_level"] == 2
    assert not a["education"][1]["confirmed"]   # свидетельства об ординатуре среди проверенных нет
    assert not a["red_flags"]
    assert any("без отдельной подготовки" in w for w in a["warnings"])
    assert any("специальностей при стаже" in w for w in a["warnings"])
    assert a["reviews"]["count"] == 1 and a["reviews"]["mean"] == 5


def test_experience_longer_than_career_is_red_flag():
    a = analyze_doctor(ydoc_record(experience_years=15), TODAY)
    assert any("Заявленный стаж 15 лет" in f for f in a["red_flags"])


def test_foreign_education_detected():
    edu = [{"institution": "Первый МГМУ им. И.М. Сеченова", "year": 2005, "specialty": "Стоматология",
            "kind": "Базовое образование"}]
    a = analyze_doctor(ydoc_record(education=edu, experience_years=20, specialties=["Стоматолог"]), TODAY)
    assert a["foreign"] and a["foreign_countries"] == ["Россия"] and a["foreign_verified"]
    # без отметки «Документы проверены» зарубежный диплом — только слова анкеты
    a = analyze_doctor(ydoc_record(education=edu, experience_years=20, specialties=["Стоматолог"],
                                   documents_verified={"education": False}, document_types=[]), TODAY)
    assert a["foreign"] and not a["foreign_verified"] and not a["education"][0]["confirmed"]
    assert "obrnadzor.gov.ru" in a["education"][0]["how_to_verify"][0]


def test_expired_certificate_is_a_warning():
    a = analyze_doctor(ydoc_record(document_types=["Диплом о медицинском образовании",
                                                   "Сертификат специалиста. Документ уже недействителен"]), TODAY)
    assert any("недействителен" in w for w in a["warnings"]) and not a["red_flags"]


def test_free_text_check():
    r = check_text("Окончил КГМА им. И.К. Ахунбаева в 2010 году. Клиническая ординатура по ортопедии (2010–2012). "
                   "Стаж 20 лет. Сертификат Master of Implantology, International Academy, 2019. "
                   "Стажировка в Сеуле (Osstem, 2018)", TODAY)
    types = [c["claim_type"] for c in r["claims"]]
    assert types[:2] == ["state_diploma", "postgrad"] and len(r["claims"]) == 4
    assert r["graduation_year"] == 2010 and r["experience"] == 20
    assert any("Стаж 20 лет больше" in f for f in r["red_flags"])
    assert any(c["foreign"] for c in r["claims"])
    assert not any("obrnadzor" in h for c in r["claims"] for h in c["how_to_verify"])   # Корея: такого сервиса нет
    assert "противоречия" in r["verdict"]


def nuxt_page(context):
    """Страница YDoc: данные лежат плоским списком, где значения ссылаются друг на друга номерами."""
    flat = []

    def put(v):
        i = len(flat)
        flat.append(None)
        if isinstance(v, dict):
            flat[i] = {k: put(x) for k, x in v.items()}
        elif isinstance(v, list):
            flat[i] = [put(x) for x in v]
        else:
            flat[i] = v
        return i
    flat.append(["ShallowReactive", 1])
    put({"state": {"$spage-context": context}})
    return f'<h1>x</h1><script type="application/json" id="__NUXT_DATA__">{json.dumps(flat, ensure_ascii=False)}</script>'


def profile_context(**over):
    review = {"id": 7, "dt_created": "2026-08-01 10:00:00", "avg_rate": 1, "is_negative": False, "is_deleted": False,
              "is_unconfirmed": False, "is_hidden_for_verification": False, "comment": "Лечила <b>канал</b> под микроскопом",
              "comment_plus": "Сделали снимок", "comment_minus": None, "lpuaddr_text": "Стоматология «Тест», ул. Тестовая",
              "review_verification_statuses": ["Подтверждён записью на&nbsp;приём", "Проверен модератором"]}
    ctx = {
        "doctor": {"fio": "Иванов Иван Иванович", "forges_documents": False, "allrates": 1, "dt_modified": 1788220800},
        "doctor_display": {"experience_data": 12, "has_trust_sign": True, "fake_document_type_list": [],
                           "category_document": {"category": 3, "valid_until": None}},
        "doctor_town_specialities": [{"name": "Стоматолог-хирург"}],
        "doctor_educations": [{"year2": "2014", "university": {"name": "КГМА"}, "get_edtype_display": "базовое образование",
                               "base_spec": {"name": "Стоматология"}, "official_spec": None}],
        "doctor_courses": [{"year": "2026", "name": "Эндодонтия"}],
        "doctor_documents": [{"doc_type": {"name": "Диплом о медицинском образовании"}, "hide": True}],
        "doctor_manipulations": [{"frequency": 30, "mtype": {"name": "Пульпит зуба", "translit": "pulpit-zuba"}},
                                 {"frequency": 10, "mtype": {"name": "Периодонтит", "translit": "periodontit"}}],
        "lpu_addresses_serialized": json.dumps([{"lpu_id": 5, "lpu": {"name": "Стоматология «Тест»", "translit": "5-test"},
                                                 "address": "ул. Тестовая, 1", "lat": 42.87, "lon": 74.6,
                                                 "workplaces": [{"spec": {"name": "Стоматолог"}, "age_min": 14}]}]),
        "rates": {"__items__": [review]},
    }
    ctx.update(over)
    return ctx


def test_parse_profile_from_embedded_data():
    d = parse_profile(nuxt_page(profile_context()), "/bishkek/vrach/9-ivanov/")
    assert d["name"] == "Иванов Иван Иванович" and d["experience_years"] == 12
    assert d["specialties"] == ["Стоматолог-хирург"] and d["documents_verified"]["education"]
    assert d["education"][0] == {"institution": "КГМА", "year": 2014, "specialty": "Стоматология", "kind": "Базовое образование"}
    assert d["education"][1]["specialty"] == "Эндодонтия" and "Курсы" in d["education"][1]["kind"]
    assert d["workplaces"][0]["slug"] == "5-test" and d["workplaces"][0]["lng"] == 74.6 and d["workplaces"][0]["age_from"] == 14
    assert [(t["name"], t["share"]) for t in d["treats"]] == [("Пульпит зуба", 75), ("Периодонтит", 25)]
    assert d["category_claimed"] == "высшая категория" and not d["documents_verified"]["category"]
    r = d["reviews"][0]
    assert r["rating"] == 4 and r["verified"] and r["topics"] == ["endo", "microscope", "xray"]
    assert "Лечила" not in json.dumps(d, ensure_ascii=False)      # тексты отзывов не храним


def test_hidden_and_deleted_reviews_are_skipped():
    ctx = profile_context()
    ctx["rates"]["__items__"] += [{"id": 8, "is_deleted": True}, {"id": 9, "is_hidden_for_verification": True}]
    assert [r["id"] for r in parse_profile(nuxt_page(ctx), "/x/")["reviews"]] == ["7"]


def test_review_topics_need_a_tooth_canal_or_nerve():
    assert review_topics("Удалили нерв и запломбировали три канала") == ["endo"]
    assert review_topics("Воспалился нерв, поставили коффердам") == ["endo", "rubber_dam"]
    assert review_topics("Потратила все нервы, нервничала зря") == []
    assert review_topics("Смотрите мой телеканал") == []


def test_crawl_result_is_rejected_when_site_changes():
    page = "<html><h1>Новая вёрстка</h1></html>"
    empty = [parse_profile(page, f"/bishkek/vrach/{i}-x/") for i in range(200)]
    assert "нет имени" in looks_broken(empty)
    good = [parse_profile(nuxt_page(profile_context()), f"/bishkek/vrach/{i}-x/") for i in range(200)]
    assert looks_broken(good) is None and "всего" in looks_broken(good[:5])


def test_moderated_review_is_not_a_confirmed_visit():
    rows = [{"rating": 5, "verified": True, "verification": ["Проверен искусственным интеллектом", "Проверен модератором"],
             "topics": ["microscope"]},
            {"rating": 5, "verified": True, "verification": ["Записан со слов пациента по телефону"], "topics": ["endo"]},
            {"rating": 5, "verified": True, "verification": ["Проверен модератором"], "topics": ["microscope"], "abroad": True},
            {"rating": 1, "verified": True, "verification": ["Подтверждён записью на приём"], "topics": ["endo"]}]
    s = summarize_reviews(rows)
    assert (s["count"], s["verified"], s["moderated"], s["abroad"], s["negative"]) == (4, 2, 2, 1, 1)
    assert s["topics"]["endo"] == {"count": 1, "confirmed": 1, "here": 1}          # жалоба не доказывает хорошее лечение
    assert s["topics"]["microscope"] == {"count": 2, "confirmed": 0, "here": 1}


def test_forged_document_is_a_red_flag():
    d = parse_profile(nuxt_page(profile_context(doctor={"fio": "Х", "forges_documents": True})), "/bishkek/vrach/1-x/")
    assert any("поддельный" in f for f in analyze_doctor(d)["red_flags"])


def test_link_workplace_by_distance_and_name():
    near = Clinic(id="a", name="Эстет", address="3-й мкр, 14/2", coordinates={"lat": 42.83776, "lng": 74.61786})
    other = Clinic(id="b", name="Другая", address="3-й мкр, 14/2", coordinates={"lat": 42.83770, "lng": 74.61780})
    far = Clinic(id="c", name="Эстет", address="далеко", coordinates={"lat": 42.90, "lng": 74.70})
    clinic, how = link_workplace({"name": "Стоматология «Эстет»", "lat": 42.837756, "lng": 74.617858}, [near, other, far])
    assert clinic.id == "a" and how == "название и адрес"
    clinic, _ = link_workplace({"name": "Стоматология «Нет»", "lat": 42.0, "lng": 74.0}, [near, far])
    assert clinic is None
