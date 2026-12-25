from app.doctor_rank import rank_doctors, score_doctor
from app.endo import CASES, GUIDE, SOURCES, canals_in, classify, endo_courses, guide_for, market, price_lines, read_prices
from tests.test_doctor_rank import clinic, doctor, edu


def price(lpu=5, *names):
    items = [{"group": "Терапия", "name": n, "price": p} for n, p in names]
    return read_prices({"lpu_id": lpu, "name": f"Стоматология {lpu}", "url": "https://ydoc.kg/x", "updated": "2026-08-04", "items": items})


def endo_doctor(name, lpu=None, topics=None, treats=(), specialties=("Стоматолог", "Стоматолог-эндодонтист"), cid="c1", **kw):
    d = doctor(name, specialties, **kw)
    d["clinics"] = [{"clinic_id": cid, "clinic_name": cid, "clinic_address": "", "lpu_id": lpu}]
    d["treats"] = list(treats)
    if topics:
        n = max(t["count"] for t in topics.values())
        d["reviews"] = {"count": n, "verified": n, "mean": 5.0, "negative": 0, "topics": topics}
    return d


ROWS = {"c1": clinic("c1", services=()), "micro": clinic("micro"), "day": clinic("day", services=())}
ROWS["night"] = clinic("night", services=())
ROWS["night"]["clinic"].is_24_7 = True


def test_canal_count_is_read_only_when_stated():
    assert canals_in("Пульпит 3-канальный") == 3
    assert canals_in("Эндодонтическое лечение пульпита: 2 канала") == 2
    assert canals_in("Лечение зуба с 1 каналом") == 1
    assert canals_in("Лечение трёхканального зуба") == 3
    assert canals_in("Пульпит (1-2 канала)") is None and canals_in("Пульпит (более 2 каналов)") is None
    assert canals_in("Лечение пульпита") is None
    assert canals_in("Лечение каналов (Пульпит, 3-корн.)") == 3 and canals_in("Распломбировка двухканального зуба") == 2


def test_price_lines_are_sorted_into_topics():
    assert classify("Пульпит 1-канальный") == ["whole"]
    assert classify("Распломбировка 1-го канала") == ["retreat"]
    assert classify("Извлечение фрагмента инструмента из канала") == ["instrument"]
    assert classify("Лечение пульпита молочного зуба с применением MTA") == ["kid_canals"]
    assert classify("Биологический метод лечения пульпита") == ["vital"]
    assert classify("Раббердам") == ["rubber_dam"]
    assert classify("3D КТ") == ["ct"]
    assert classify("Механическая обработка 3 каналов") == ["steps"]
    assert classify("Лечение пульпита временного зуба") == ["kid_canals"]      # временный — значит молочный
    assert classify("Удаление временного зуба по поводу периодонтита") == []
    assert classify("Реэндодонтия") == ["retreat"]
    assert classify("Ортопантомография") == [] and classify("Отбеливание 1 депульпированного зуба") == []
    assert classify("Optragate") == []                 # ретрактор губ, а не раббердам


def test_price_lines_follow_the_case():
    p = price(5, ("Пульпит 1-канальный", 4500), ("Пульпит 3-канальный", 9000), ("Распломбировка канала", 1500),
              ("Пломбирование 3 каналов", 10000))
    assert [l["price"] for l in price_lines(p, "molar")["lines"]] == [9000]      # этап «пломбирование» не показываем
    assert [l["price"] for l in price_lines(p, "front")["lines"]] == [4500]
    assert [l["price"] for l in price_lines(p, "retreat")["lines"]] == [1500]
    assert price_lines(p, "kid") is None and price_lines(None, "molar") is None


def test_market_counts_only_whole_pulpitis_prices():
    m = market({5: price(5, ("Пульпит 3-канальный", 9000), ("Пломбирование 3 каналов", 10000)),
                6: price(6, ("Лечение пульпита 3 канала", 6000), ("Лечение пульпита", 4500))})
    assert m == {"clinics": 2, "rows": [{"canals": 3, "min": 6000, "max": 9000, "median": 7500, "count": 2}]}


def test_patients_words_and_treatment_profile_raise_the_doctor():
    silent = endo_doctor("Молчит")
    profile = endo_doctor("Профиль", treats=[{"name": "Пульпит зуба", "share": 36}])
    proven = endo_doctor("Доказан", topics={"endo": {"count": 2, "confirmed": 2, "here": 2},
                                            "microscope": {"count": 1, "confirmed": 1, "here": 1}})
    ranked = rank_doctors([silent, profile, proven], "endo", ROWS)
    assert [r["name"] for r in ranked] == ["Доказан", "Профиль", "Молчит"]
    texts = {r["text"]: r["basis"] for r in ranked[0]["reasons"]}
    assert any(t.startswith("Пациенты пишут, что врач лечил") and b == "подтверждено" for t, b in texts.items())
    assert any("профиле лечения" in r["text"] and r["basis"] == "заявлено" for r in ranked[1]["reasons"])


def test_unconfirmed_visit_is_only_a_claim_and_foreign_microscope_does_not_count():
    d = endo_doctor("Врач", topics={"endo": {"count": 1, "confirmed": 0, "here": 1},
                                    "microscope": {"count": 1, "confirmed": 1, "here": 0}})
    reasons = score_doctor(d, "endo", ROWS)["reasons"]
    assert any("лечил им каналы" in r["text"] and r["basis"] == "заявлено" for r in reasons)
    assert not any("работал с микроскопом" in r["text"] for r in reasons)


def test_case_changes_the_order():
    general_retreat = endo_doctor("Общий", lpu=5, specialties=("Стоматолог",))
    endo = endo_doctor("Эндо")
    prices = {5: price(5, ("Перелечивание канала", 5000), ("Извлечение инструмента", 8000), ("Раббердам", 600))}
    assert rank_doctors([general_retreat, endo], "endo", ROWS, case="retreat", prices=prices)[0]["name"] == "Эндо"
    gap = {c: score_doctor(endo, "endo", ROWS, c)["score"] - score_doctor(endo_doctor("О", specialties=("Стоматолог",)), "endo", ROWS, c)["score"]
           for c in ("front", "molar", "retreat")}
    assert gap["front"] < gap["molar"] < gap["retreat"]        # чем сложнее зуб, тем важнее специализация


def test_acute_pain_prefers_a_clinic_open_at_night():
    day, night = endo_doctor("День", cid="day"), endo_doctor("Ночь", cid="night")
    assert rank_doctors([day, night], "endo", ROWS, case="acute")[0]["name"] == "Ночь"
    assert score_doctor(day, "endo", ROWS)["score"] == score_doctor(night, "endo", ROWS)["score"]


def test_doctor_is_shown_at_the_better_equipped_workplace():
    d = endo_doctor("Двойной")
    d["clinics"].append({"clinic_id": "micro", "clinic_name": "micro", "clinic_address": "", "lpu_id": None})
    r = score_doctor(d, "endo", ROWS, "molar")
    assert r["clinic"]["id"] == "micro" and r["equipment"]


def test_baby_tooth_needs_a_childrens_dentist():
    kid = endo_doctor("Детский", specialties=("Детский стоматолог",), education=[edu("Ординатура", "Стоматология детская")])
    assert score_doctor(kid, "endo", ROWS, "kid")["profile_match"]
    assert score_doctor(kid, "endo", ROWS) is None
    assert score_doctor(endo_doctor("Эндо"), "endo", ROWS, "kid") is None
    assert score_doctor(endo_doctor("Орто", specialties=("Детский стоматолог-ортопед",)), "endo", ROWS, "kid") is None


def test_every_medical_claim_has_a_source():
    for item in GUIDE["see"] + GUIDE["stop"] + [GUIDE["emergency"]]:
        assert SOURCES[item["source"]]["url"].startswith("https://")
    for case in CASES:
        g = guide_for(case)
        assert len(g["hint_sources"]) == len(CASES[case]["sources"])
        if g["hint"] and "%" in g["hint"]:
            assert g["hint_sources"], case


def test_scores_stay_between_0_and_100():
    d = endo_doctor("Всё", lpu=5, treats=[{"name": "Пульпит зуба", "share": 90}],
                    topics={k: {"count": 9, "confirmed": 9, "here": 9} for k in ("endo", "microscope", "rubber_dam")},
                    exp=40, verified=True, cid="micro",
                    education=[edu("Базовое образование", "Стоматология", confirmed=True), edu("Ординатура", "Эндодонтия", confirmed=True)])
    prices = {5: price(5, ("Раббердам", 600), ("Пульпит 3 канала", 9000), ("Перелечивание канала", 1), ("КТ", 1), ("Извлечение инструмента", 1))}
    for case in CASES:
        r = score_doctor(d, "endo", ROWS, case, prices)
        assert r is None or 0 <= r["score"] <= 100
    assert score_doctor(d, "endo", ROWS, "retreat", prices)["score"] >= 95


def test_api_returns_cases_guide_and_sources():
    from fastapi.testclient import TestClient
    from app.api import app
    client = TestClient(app)
    meta = client.get("/api/meta").json()["doctor_needs"]
    assert [c["id"] for c in meta["endo"]["cases"]] == list(CASES) and meta["caries"]["cases"] == []
    for case in CASES:
        res = client.post("/api/recommend/doctors", json={"need": "endo", "case": case, "limit": 5}).json()
        assert res["case"] == case and res["items"] and res["guide"]["emergency"]["source"]["url"]
    assert client.post("/api/recommend/doctors", json={"need": "endo", "case": "нет"}).status_code == 400
    assert client.post("/api/recommend/doctors", json={"need": "caries"}).json()["guide"] is None


def test_price_page_is_reduced_to_root_canal_lines():
    from tests.test_doctors import nuxt_page
    from tools.crawl_ydoc_prices import clinic_slugs, parse_prices

    def item(name, full):
        return {"name": name, "prices": {"full": full, "club": None}}
    page = nuxt_page({"lpu": {"id": 5, "translit": "5-test", "name": "Стоматология «Тест»", "h24": True, "has_fraud_mark": False},
                      "lastmod": "2026-08-04 10:17:57",
                      "data": [{"name": "Терапия", "sublist": [item("Пульпит 3-канальный", "9000.00"), item("Раббердам", "600.00"),
                                                               item("Чистка зубов", "3500.00"), item("Канал по договорённости", None)]}]})
    c = parse_prices(page)
    assert c["lpu_id"] == 5 and c["price_lines"] == 4 and c["updated"] == "2026-08-04" and c["round_the_clock"]
    assert [(i["name"], i["price"]) for i in c["items"]] == [("Пульпит 3-канальный", 9000), ("Раббердам", 600),
                                                             ("Канал по договорённости", None)]
    assert parse_prices("<html>новая вёрстка</html>") is None
    assert clinic_slugs('<a href="https://ydoc.kg/bishkek/lpu/5-test/price/#x"><a href="/bishkek/lpu/5-test/">') == ["5-test"]


def test_clinic_words_never_outweigh_the_doctor():
    """Всё, что клиника пишет о себе, весит меньше, чем специальность врача: иначе весь верх списка займёт одна клиника."""
    prices = {5: price(5, ("Раббердам", 600), ("Пульпит 3 канала", 9000), ("Перелечивание канала", 1), ("КТ", 1),
                       ("Микроскоп", 1), ("Извлечение инструмента", 1))}
    general = endo_doctor("Общий в клинике с прайсом", lpu=5, specialties=("Стоматолог",))
    specialist = endo_doctor("Эндодонтист без прайса")
    for case in ("any", "molar", "front", "retreat"):
        assert rank_doctors([general, specialist], "endo", ROWS, case=case, prices=prices)[0]["name"].startswith("Эндодонтист"), case


def test_doctor_with_root_canal_courses_beats_a_bare_specialty_label():
    """«Эндодонтист» — самоназвание. Врач с тремя курсами по каналам не должен теряться внизу списка."""
    course = lambda name, year: edu("Курсы повышения квалификации", name, None, year)
    trained = endo_doctor("С курсами", specialties=("Стоматолог",), education=[
        course("«Основные критерии успеха в эндодонтии. Перелечивание»", 2014), course("Семинар «Простая эндодонтия»", 2017),
        course("Вебинар «Алгоритмы обнаружения дополнительных корневых каналов»", 2021)])
    label = endo_doctor("Только название")
    general = endo_doctor("Обычный", specialties=("Стоматолог",))
    ranked = rank_doctors([label, general, trained], "endo", ROWS, case="molar")
    assert [r["name"] for r in ranked] == ["С курсами", "Только название", "Обычный"]
    assert ranked[0]["trained"] and not ranked[0]["profile_match"]
    text = next(r["text"] for r in ranked[0]["reasons"] if r["text"].startswith("Учёба именно по каналам"))
    assert "(3)" in text and text.index("2021") < text.index("2017") < text.index("2014")
    assert len(rank_doctors([label, general, trained], "endo", ROWS, only_profile=True)) == 2


def test_only_real_root_canal_courses_count():
    names = ["Международный конгресс «Эстетика, эндодонтия и имплантация сегодня»", "«Изготовление виниров. Постэндодонтическое лечение»",
             "Имплантация", "Семинар «Простая эндодонтия»", "Семинар  «Простая эндодонтия»", "Внедрение операционного микроскопа"]
    found = endo_courses([edu("Курсы повышения квалификации", n, None, 2017) for n in names])
    assert [e["specialty"] for e in found] == [names[3], names[5]]


def test_price_section_tells_baby_teeth_and_retreatment_apart():
    assert classify("Пульпит", "Детский прайс") == ["kid_canals"] and classify("Пульпит", "Терапия") == ["whole"]
    assert classify("Биологический метод лечения пульпита постоянного зуба", "Детский прием") == ["vital"]
    assert classify("Размягчающий материал", "ВТОРИЧНОЕ ЛЕЧЕНИЕ КАНАЛОВ") == ["retreat"]
    assert classify("ДВУХКАНАЛЬНЫЙ ЗУБ (ДЕПУЛЬПАЦИЯ, ОБРАБОТКА КАНАЛОВ, ПЛОМБИРОВАНИЕ КАНАЛОВ)") == ["whole"]
    for step in ("Апекс-локатор-определение длины 3 трех каналов", "Эндо наконечник - работа в 4 четырех каналах",
                 "Механическое прохождение 1-го канала"):
        assert classify(step) == ["steps"], step
    assert classify("Культевая вкладка одноканальная") == [] and classify("Биомикроскопия") == []
    kids = read_prices({"lpu_id": 1, "name": "«Первая детская стоматология»", "url": "", "items": [{"name": "Пульпит", "price": 4500}]})
    assert "whole" not in kids["features"]


def test_arsenic_in_the_price_list_is_a_warning():
    for name in ("Депульпирование мышъяком (1 единица)", "Лечение мышьяковистой пастой в 3 приема"):
        assert classify(name) == ["arsenic"]
    prices = {5: price(5, ("Пульпит 1-канальный", 3000), ("Депульпирование мышьяком", 2500)), 6: price(6, ("Пульпит 1-канальный", 3000))}
    bad, good = endo_doctor("Плохая клиника", lpu=5), endo_doctor("Хорошая клиника", lpu=6)
    ranked = rank_doctors([bad, good], "endo", ROWS, prices=prices)
    assert [r["name"] for r in ranked] == ["Хорошая клиника", "Плохая клиника"]
    warning = next(r for r in ranked[1]["reasons"] if r["sign"] == "-")
    assert "мышьяк" in warning["text"] and warning["points"] < 0
