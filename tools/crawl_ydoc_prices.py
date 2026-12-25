"""Собрать с YDoc прайсы стоматологий: только строки про лечение пульпита и каналов.

    python -m tools.crawl_ydoc_prices

По прайсу видно, что клиника действительно делает: лечит ли пульпит, берётся ли за перелечивание, достаёт ли обломки
инструментов, берёт ли деньги за раббердам и сколько стоит зуб с одним, двумя и тремя каналами.
Какие клиники обходим: те, где работают врачи из data/ydoc_doctors.json, и те, что стоят на страницах YDoc
«Лечение пульпита», «Лечение каналов» и похожих. Одна страница на клинику, результат — data/ydoc_prices.json.
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Callable, Dict, List, Optional

from tools.crawl_ydoc import BASE, _get, _text, page_context

DATA = Path(__file__).resolve().parent.parent / "data"
OUT = DATA / "ydoc_prices.json"
DOCTORS = DATA / "ydoc_doctors.json"
SERVICE_PAGES = ("lechenie-pulpita", "lechenie-kanalov", "lechenie-detskogo-pulpita",
                 "udalenie-inorodnogo-tela-iz-zubnogo-kanala", "rezekciya-verhushki-kornya-zuba", "snimok-zuba",
                 "kt-zubnyh-ryadov", "stomatologiya/lechenie-zubov")

# Что сохраняем из прайса. Значение строк разбирает app/endo.py, здесь только грубый отбор.
RELEVANT = re.compile(r"канал|пульп|периодонт|эндодонт|микроскоп|раббердам|рабердам|коффердам|кофердам|\bmta\b|\bмта\b"
                      r"|biodentin|биодентин|девитализ|мышьяк|нерв|снимок|снимк|рентген|визиограф|\bкт\b|томограф", re.I)
NOT_DENTAL = re.compile(r"слезн|слухов|спин|позвон|цервикал|фаллоп|матк|желч", re.I)


def clinic_slugs(list_html: str) -> List[str]:
    return list(dict.fromkeys(re.findall(r"/bishkek/lpu/(\d+-[^/\"#? >]+)/", list_html)))


def parse_prices(page: str) -> Optional[Dict]:
    ctx = page_context(page)
    lpu = ctx.get("lpu") or {}
    if not lpu.get("id"):
        return None
    rows, total = [], 0
    for group in ctx.get("data") or []:
        for item in (group or {}).get("sublist") or []:
            total += 1
            name = _text(item.get("name"))
            full = (item.get("prices") or {}).get("full")
            if RELEVANT.search(name) and not NOT_DENTAL.search(name):
                rows.append({"group": _text(group.get("name")), "name": name,
                             "price": round(float(full)) if full not in (None, "") else None})
    return {"lpu_id": lpu["id"], "slug": lpu.get("translit"), "name": _text(lpu.get("name")),
            "url": f"{BASE}/bishkek/lpu/{lpu.get('translit')}/price/", "updated": (ctx.get("lastmod") or "")[:10] or None,
            "round_the_clock": bool(lpu.get("h24")), "fraud_mark": bool(lpu.get("has_fraud_mark")),
            "price_lines": total, "items": rows}


def crawl(doctors: List[Dict], opener: Callable = urllib.request.urlopen, pause: float = 1.0, workers: int = 2) -> List[Dict]:
    slugs = [w["slug"] for d in doctors for w in d.get("workplaces") or [] if w.get("slug")]
    for service in SERVICE_PAGES:
        try:
            slugs += clinic_slugs(_get(f"{BASE}/bishkek/uslugi/{service}/", opener))
        except urllib.error.HTTPError as exc:
            print(f"  ! {service}: {exc}", file=sys.stderr)
        time.sleep(pause)
    slugs = list(dict.fromkeys(slugs))

    def fetch(slug: str) -> Optional[Dict]:
        try:
            return parse_prices(_get(f"{BASE}/bishkek/lpu/{slug}/price/", opener))
        except urllib.error.HTTPError as exc:
            if exc.code != 404:                       # 404 — у клиники нет прайса, это нормально
                print(f"  ! {slug}: {exc}", file=sys.stderr)
        except Exception as exc:  # noqa: BLE001 — одна клиника не должна останавливать сбор
            print(f"  ! {slug}: {exc}", file=sys.stderr)
        finally:
            time.sleep(pause)
        return None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        found = [c for c in pool.map(fetch, slugs) if c]
    print(f"  клиник просмотрено: {len(slugs)}, страниц прочитано: {len(found)}", file=sys.stderr)
    return found


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pause", type=float, default=1.0, help="пауза между запросами, сек")
    ap.add_argument("--workers", type=int, default=2, help="сколько страниц качать одновременно")
    args = ap.parse_args(argv)
    doctors = json.loads(DOCTORS.read_text(encoding="utf-8"))["doctors"]
    clinics = crawl(doctors, pause=args.pause, workers=args.workers)
    if not any(c["items"] for c in clinics):
        print("Не сохраняю: ни в одном прайсе не нашлось лечения каналов. Похоже, YDoc изменил страницы.", file=sys.stderr)
        return 1
    clinics.sort(key=lambda c: c["lpu_id"])
    OUT.write_text(json.dumps({"meta": {"source": "https://ydoc.kg — прайсы клиник", "fetched": date.today().isoformat(),
                                        "clinics": len(clinics), "with_prices": sum(1 for c in clinics if c["price_lines"])},
                               "clinics": clinics}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"Прайсов: {sum(1 for c in clinics if c['price_lines'])}, "
          f"с лечением каналов: {sum(1 for c in clinics if c['items'])} → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
