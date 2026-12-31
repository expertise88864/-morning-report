"""醫學文獻:列過的不再列、整週收齊再排序、綜合期刊的皮膚科論文、歐洲藥品安全通知(2026-12-31 使用者同意)。

「列過哪些」直接看寄出信件的存檔(`state/emails`),所以只有真的寄到讀者手上的才算列過,也不必多一個 state 檔。
重要性只看 PubMed 的類別與標題字樣,不讀內文、不做臨床解讀;不呼叫付費 API。
"""
import datetime as dt
import gzip
import html as _html
import re
import sys
import time
import zlib
from pathlib import Path

from journal_selection import articles

_EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
_EMA = "https://www.ema.europa.eu/en/documents/report/dhpc-output-json-report_en.json"
#: 綜合期刊只收標題寫到皮膚病的;NEJM 本來就有自己的一格,寫到皮膚病的排前面
WIDER = "大型期刊的皮膚科論文"
_WIDER_JOURNALS = ("Lancet", "JAMA", "BMJ", "Nat Med", "Ann Intern Med", "Cochrane Database Syst Rev", "N Engl J Med")
_TOPICS = ("dermatology", "dermatologic", "dermatitis", "eczema", "psoriasis", "psoriatic", "acne", "rosacea", "alopecia", "urticaria",
           "angioedema", "hidradenitis", "pemphigus", "pemphigoid", "vitiligo", "prurigo", "pruritus", "melanoma", "basal cell carcinoma",
           "cutaneous", "skin", "scabies", "tinea", "warts", "cellulitis", "leprosy", "epidermolysis", "Stevens-Johnson", "zoster")
#: 今天沒抓到的期刊、要提醒的安全通知(每班重抓時清空)
FAILED: list = []
NOTICES: list = []

#: 明確寫隨機分派的才能叫隨機試驗;「非隨機」「準隨機」不算
_RANDOMIZED = r"(?<!non-)(?<!non )(?<!not )(?<!quasi-)\brandomi[sz]ed\b"
_KINDS = (
    ("指引", {"practice guideline", "guideline", "consensus development conference"},
     r"\bguidelines?\b|\bconsensus\b|\bposition (?:paper|statement)\b"),
    ("試驗", {"randomized controlled trial", "clinical trial, phase iii"},
     r"\brandomi[sz]ed\b|\bphase (?:3|III)\b|\bplacebo-controlled\b|\bdouble-blind\b"),
    ("統合分析", {"meta-analysis", "systematic review", "network meta-analysis"}, r"\bmeta-analys[ei]s\b|\bsystematic review\b"),
    ("", set(), r"\bcohort\b|\bregistry\b|\bpopulation-based\b|\bnationwide\b|\bmulti-?cent(?:er|re)\b"),
)


def _trial(types: set, title: str) -> str:
    """臨床試驗的說法:第三期不一定是隨機試驗(可能只有一組),沒寫隨機就不說隨機。"""
    if "randomized controlled trial" in types or re.search(_RANDOMIZED, title, re.I):
        return "隨機試驗"
    if "clinical trial, phase iii" in types or re.search(r"\bphase (?:3|III)\b", title, re.I):
        return "第三期試驗"
    return "臨床試驗" if re.search(r"\bplacebo-controlled\b|\bdouble-blind\b", title, re.I) else ""      # 只寫「非隨機」的不加標籤


def _rank(item: dict) -> tuple:
    """(排第幾, 類別的說法);社論、來函不管談的是什麼都排最後。"""
    kinds_said = item.get("pubtype") or []
    types = {str(t).casefold() for t in (kinds_said if isinstance(kinds_said, list) else [kinds_said])}
    title = str(item.get("title") or "")
    if types & {"editorial", "letter", "news", "biography", "historical article"}:
        return len(_KINDS) + 2, ""
    pooled = types & _KINDS[2][1] or re.search(_KINDS[2][2], title, re.I)     # 整理很多試驗的,不是一個試驗
    for n, (said, kinds, words) in enumerate(_KINDS):
        if n == 1 and pooled:
            continue
        if types & kinds or re.search(words, title, re.I):
            return n, _trial(types, title) if n == 1 else said
    return len(_KINDS) + ("case reports" in types), ""


def listed_before(emails: Path, now: dt.datetime, days: int = 35) -> set:
    """近幾天寄出的信裡列過的 PubMed 編號與安全通知網址;某一天的存檔讀不動就略過那一天。"""
    seen: set = set()
    for back in range(days + 1):
        path = Path(emails) / f"{now.date() - dt.timedelta(days=back)}.html.gz"
        if not path.exists():
            continue
        try:
            text = gzip.decompress(path.read_bytes()).decode("utf-8", "replace")
        except (OSError, EOFError, ValueError, zlib.error) as e:
            print(f"[journals] {path.name} 讀不動,那天列過的可能再出現: {type(e).__name__}", file=sys.stderr)
            continue
        seen.update(re.findall(r"pubmed\.ncbi\.nlm\.nih\.gov/(\d+)", text))
        seen.update(re.findall(r"https://www\.ema\.europa\.eu/en/medicines/dhpc/[\w./-]+", text))
    return seen


def _part(answer, key: str, kind: type):
    """回應裡要的那一段。網站回錯誤(429、5xx,或內容不是資料)要算沒抓到,不能當成「沒有文章」。"""
    if getattr(answer, "status_code", 200) >= 400:
        raise RuntimeError(f"HTTP {answer.status_code}")
    got = answer.json().get(key)
    if not isinstance(got, kind):
        raise ValueError(f"沒有 {key}")
    return got


def _week(get, term: str) -> tuple:
    """近 7 天進 PubMed 的全部文章:(編號由新到舊, 摘要資料)。"""
    found = _part(get(_EUTILS + "esearch.fcgi", params={"db": "pubmed", "term": term, "reldate": "7", "datetype": "edat",
                                                  "retmode": "json", "retmax": "200"}, timeout=20),
                  "esearchresult", dict)
    ids = found["idlist"]
    if str(found.get("count") or "0").isdigit() and int(found.get("count") or 0) > len(ids):
        print(f"[journals] {term[:40]} 本週 {found['count']} 篇,只看最新 {len(ids)} 篇", file=sys.stderr)
    if not ids:
        return [], {}
    got = get(_EUTILS + "esummary.fcgi", params={"db": "pubmed", "id": ",".join(ids), "retmode": "json"}, timeout=20)
    records = _part(got, "result", dict)
    kept = {pid: records[pid] for pid in ids if isinstance(records.get(pid), dict) and isinstance(records[pid].get("title"), str) and records[pid]["title"].strip()}
    if len(kept) < len(ids):
        print(f"[journals] {term[:40]} 有 {len(ids) - len(kept)} 篇的資料格式不對或沒有標題,略過", file=sys.stderr)
    if not kept:
        raise ValueError("沒有標題")
    return [pid for pid in ids if pid in kept], kept


def _best(ids: list, records: dict, name: str, limit: int, seen: set, first: set = frozenset()) -> list:
    """沒列過的裡面最值得看的幾篇;同樣重要的新的在前。"""
    new = [pid for pid in ids if pid not in seen]
    new.sort(key=lambda pid: (pid not in first, _rank(records.get(pid) or {})[0]))
    out = articles(new, records, name, limit)
    for one in out:
        if said := _rank(records.get(one["pmid"]) or {})[1]:
            one["kind"] = said
        if name == WIDER:
            one["source"] = str((records.get(one["pmid"]) or {}).get("source") or "")
    return out


def collect(get, journals: list, limit: int, emails: Path, now: dt.datetime, wider: bool = True) -> list:
    """各期刊本週還沒列過的文章;一本抓不到不影響其他本,記在 `FAILED`。"""
    FAILED.clear()
    seen, out = listed_before(emails, now), []
    skin: list = []
    big: list = []
    if wider:
        try:
            skin, records = _week(get, "({}) AND ({})".format(" OR ".join(f'"{j}"[ta]' for j in _WIDER_JOURNALS),
                                                              " OR ".join(f'"{t}"[ti]' for t in _TOPICS)))
            elsewhere = [pid for pid in skin if str(records[pid].get("source") or "") != "N Engl J Med"]
            big = _best(elsewhere, records, WIDER, limit + 1, seen)
            time.sleep(0.5)
        except Exception as e:      # noqa: BLE001 - 一格抓不到,其他照列
            print(f"[journals] {WIDER} 抓取失敗: {type(e).__name__}", file=sys.stderr)
            FAILED.append(WIDER)
    for short, journal in journals:
        if short == "NEJM" and wider:
            out.extend(big)
        try:
            ids, found = _week(get, f'"{journal}"[ta]')
            out.extend(_best(ids, found, short, limit, seen | {a["pmid"] for a in out}, set(skin) if short == "NEJM" else set()))
            time.sleep(0.5)         # NCBI 禮貌限速
        except Exception as e:      # noqa: BLE001
            print(f"[journals] {short} 抓取失敗: {type(e).__name__}", file=sys.stderr)
            FAILED.append(short)
    return out


def note(listed: list) -> str:
    """抓不到或沒翻成中文時說一句,不讓讀者以為本週沒有文章(12/20 的信整區是英文,沒有說明)。"""
    said = []
    if FAILED:
        said.append(f"今天抓不到 {'、'.join(FAILED)}，明天會再找。")
    if listed and not any(one.get("zh") for one in listed):
        said.append("今天標題沒有翻成中文，先列英文原題。")
    return f"<p style='margin:6px 0;font-size:14px;color:#64748b;'>{''.join(said)}</p>" if said else ""


# ── 歐洲藥品管理局(EMA)給醫療人員的安全通知 ──
_SKIN_AREAS = re.compile(r"psoria|dermat|eczema|acne|alopecia|urticaria|hidradenitis|pemphig|\bskin|vitiligo|prurigo|prurit|melanoma|rosacea"
                         r"|keratosis|mycos|hyperhidrosis|angioedema|lupus|epidermolysis", re.I)
#: 皮膚科常用、但登記的適應症不一定寫皮膚病的成分
_SKIN_DRUGS = re.compile(
    r"finasteride|dutasteride|minoxidil|tranexamic|isotretinoin|acitretin|alitretinoin|methotrexate|ciclosporin|azathioprine|mycophenol"
    r"|hydroxychloroquine|dapsone|thalidomide|spironolactone|cyproterone|doxycycline|minocycline|terbinafine|itraconazole|fluconazole"
    r"|griseofulvin|ivermectin|aciclovir|valaciclovir|famciclovir|brivudine|omalizumab|remibrutinib|rituximab|adalimumab|etanercept|infliximab"
    r"|certolizumab|\w*citinib|\w+kinumab|risankizumab|bimekizumab|brodalumab|ixekizumab|spesolimab|apremilast|dimethyl fumarate"
    r"|dupilumab|tralokinumab|lebrikizumab|nemolizumab|amlitelimab|cemiplimab|\w*degib|imiquimod|aminolevulin|methoxsalen|botulinum"
    r"|colchicine|prednisolone|triamcinolone|betamethasone|clobetasol|tacrolimus|pimecrolimus|glycopyrronium|fluorouracil", re.I)
_WHAT = {"Adverse event": "不良反應", "Restriction of indication": "限制適應症", "New contraindication": "新增禁忌", "Safety signal": "安全訊號",
         "Quality defect": "品質缺陷", "Medication error": "用藥錯誤", "Change in dosing recommendation": "劑量建議改變", "Lack of effect": "療效不足",
         "Post-authorisation measure": "上市後的新措施"}


def safety_notices(get, emails: Path, now: dt.datetime, days: int = 30) -> list:
    """近 30 天新發布、還沒列過的皮膚科用藥安全通知。只是缺貨的不算。放進 `NOTICES` 也回傳。"""
    NOTICES.clear()
    try:
        rows = _part(get(_EMA, timeout=30), "data", list)
        seen = listed_before(emails, now)
        for row in (r for r in rows if isinstance(r, dict)):
            what = [t for t in str(row.get("dhpc_type") or "").split(";") if t and t != "Medicine shortage"]
            try:
                day = dt.datetime.strptime(str(row.get("first_published_date")), "%d/%m/%Y").date()
            except ValueError:
                continue
            url, drug = str(row.get("dhpc_url") or ""), str(row.get("active_substances") or "")
            if (row.get("category") != "Human" or not what or not 0 <= (now.date() - day).days <= days or url in seen
                    or not re.fullmatch(r"https://www\.ema\.europa\.eu/en/medicines/dhpc/[\w./-]+", url)):
                continue
            if (str(row.get("atc_code_human") or "").startswith("D") or _SKIN_AREAS.search(str(row.get("therapeutic_area_mesh") or ""))
                    or _SKIN_DRUGS.search(drug)):
                NOTICES.append({"name": str(row.get("name_of_medicine") or drug), "drug": drug, "day": day, "url": url,
                                "what": "、".join(dict.fromkeys(_WHAT[t] for t in what if t in _WHAT))})
    except Exception as e:          # noqa: BLE001 - 抓不到就不顯示,不影響整封信
        print(f"[journals] 歐洲藥品安全通知抓取失敗: {type(e).__name__}", file=sys.stderr)
    return list(NOTICES)


def notices_html() -> str:
    """平常是空的;有皮膚科用藥的通知才在天氣下面出現。"""
    lines = "".join(
        f"<p style='margin:4px 0;font-size:16px;line-height:1.6;'>歐洲藥品管理局 {one['day'].month}/{one['day'].day} 發布皮膚科用藥安全通知："
        f"<a href='{_html.escape(one['url'], quote=True)}'>{_html.escape(one['name'])}</a>"
        + (f"（{_html.escape(one['drug'].replace(';', '、'))}）" if one["drug"] and one["drug"].casefold() != one["name"].casefold() else "")
        + (f"，{one['what']}" if one["what"] else "") + "。</p>"
        for one in NOTICES)
    return lines and f"<div style='margin:12px 0;'>{lines}<p style='margin:4px 0;font-size:14px;color:#64748b;'>這是歐洲的規定，台灣請以仿單為準。資料來源：EMA</p></div>"
