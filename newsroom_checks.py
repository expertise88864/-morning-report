"""分工寫稿的查核、潤稿、結論核對:交給模型的工作說明,和讀回結果的程式(由 `newsroom` 拆出,2026-12-28)。

原則:查核只列問題,要照抄草稿與素材的原句;程式核對得到原句、沒有帶進新數字,才改到信上。
"""
from __future__ import annotations

import re

import legacy_evidence as _lev
from traditional_guard import simplified_free

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_ID = _lev._ID          # 只認方括號裡的 [N12]:製程名稱也叫 N2、N3
#: 稿單欄位、則數編號這類內部記號,出現在成稿裡就是流程出錯。
_LEAK = re.compile(r"(?m)^\W*(?:選題|主軸證據|主軸|反面|看法|橋|問題|更正)[｜|]|【\d{1,3}】")


class Failed(RuntimeError):
    """這一步沒做成;整套流程作廢,寄現行版。"""


def _cells(raw: str) -> list[str]:
    """「1. **選題**｜七｜…」→ 各欄;行首編號、項目符號與粗體都不影響內容。"""
    return [c.strip().strip("*").strip() for c in re.split(r"[｜|]", re.sub(r"^[\s\-*•]*(?:\d+[.、)]\s*)?", "", raw))]


def _numbers(text: str) -> set:
    return {n.replace(",", "").rstrip(".") for n in _NUMBER.findall(_ID.sub(" ", str(text or "")))}


# ---------- 查核 ----------

CHECK = """
═══ 你的工作:查核 ═══
你是查核編輯。逐則比對上面的草稿與它引用的素材、行情資料、事實界線,只列出錯誤,不改稿。
要抓的是:素材沒有寫的事實或因果、數字或單位不對、日期寫錯(把預告寫成已發生)、主體寫反、
把可能寫成確定、和行情資料方向相反、兩則互相矛盾、同一件事寫了兩次。寫法與語氣不用管,沒有把握的不要列。
另外逐則核對這幾件最常寫錯的事:
(1) 素材說是傳聞、知情人士或公司不回應,草稿有沒有寫成已經確定?素材有「若、預計、上限、待核准」這類條件,草稿有沒有漏掉?
(2) 草稿寫「首次、史上、最大、連續幾個月」,素材有沒有同樣的話?標題說的事,同一則內文撐不撐得住?
(3) 草稿寫「還沒反映」「還沒進到價格」,逐一比對夜盤台指期、美股當日漲跌與反應表;已經動了就列。
    反過來,寫「夜盤、美股已反映」某件事,先比新聞時間與夜盤的交易時間:消息在收盤之後才出現就列。
(4) 「接下來看」提到的報告、數字或會議,素材有沒有寫不會公布、已經公布或已經開過?
(5) 目標價有沒有寫出哪家機構、哪家公司、從多少調到多少?缺機構或公司就列。
(6) 寫資金「換手、輪動、轉進」某個類股,對照反應表裡類股近五日的漲跌:五日方向相反,就列「只有單日」。
(7) 寫某個指數或股票「為什麼漲跌」,素材有沒有這樣說、是誰說的?素材給了好幾個原因,草稿只挑一個寫成「主因」也要列。
    台股白天的漲跌,用當晚才開盤的美股解釋,也要列。
(8) 素材寫「增幅、降幅幾 %」時,用旁邊的兩個數字自己算一遍,算出來差很多就列(來源也會算錯)。
(9) 寫「ADR 偏多、確認傳導」這類方向,那個數字當天漲跌不到 0.3% 或方向相反就列。
(10) 寫「缺乏證據、報導未提、尚無、沒有」時,到素材找一遍;素材其實有寫就列出那一句。
(11) 素材在數字旁寫了「主要反映產品組合、實際調幅不大、之後回落、只限某一類、依往年推估」,草稿有沒有漏掉?產品代號(HBM4 和 HBM4E、N2 和 N2P)有沒有寫錯一代?
(12) 說某家台廠「受惠、訂單、傳導鏈」,素材有沒有點名這家公司?沒有就要寫明是本報推論。
(13) 用某家公司的利多或利空當反證,有沒有寫它當天的漲跌?方向相反卻沒寫就列。
(14) 寫「M/D 我們寫…、本報問…」,那封信有沒有這句話(對照「上一封晨報」與「前幾封信請讀者等的事」)?
(15) 「誰在撐盤、資金來自哪裡」有沒有和三大法人的金額相反?寫一段期間要用近 5 日合計,寫當天才用單日。
(16) 「M/D 收盤幾點」是不是那一天的收盤?把前一天的點數配上後一天的日期就列。
(17) 兩則把同一個漲跌(例如夜盤跌 1.84%)歸給不同原因,列出證據較弱的那一則。
(18) 人名、機構名或產品名沒說是誰(「WEBs」「總統」),列出素材裡的身分或國家。
用繁體中文。每個問題一行:
問題｜則號｜草稿裡出錯的那句(照抄 30 字內)｜素材原句(照抄;素材沒寫就填「素材沒寫」)｜錯在哪裡
全部沒有問題就只輸出:沒有問題
"""


_FINE = re.compile(r"(?:沒有|沒|無|未)(?:發現|任何|明顯)*(?:問題|錯誤)")


def readable_fixes(reply: str) -> str:
    """結論核對的回覆:有一行讀得懂的更正,或明說沒有問題;都不是就算這一步失敗,不可當成核對過了。"""
    rows = [_cells(raw) for raw in str(reply or "").splitlines()]
    good = any(c[0] == "更正" and len(c) >= 4 and re.search(r"\d", c[1]) for c in rows)
    if not good and (re.search(r"更正\**\s*[｜|]", str(reply or "")) or not re.search(_FINE.pattern + r"|(?:全部|都|皆)正確|無誤", str(reply or ""))):
        raise Failed(f"close_check:unreadable:{str(reply or '').strip()[:40]}")
    return reply


def parse_issues(text: str, count: int, sources: str = "") -> dict:
    """查核結果 → `{則號: [問題]}`;看不出結論就算這一步失敗。查核抄的素材原句找不到時,提醒潤稿先自己核對。"""
    base = _flat(sources)
    found: dict = {}
    for raw in str(text or "").splitlines():
        cells = _cells(raw)
        number = re.search(r"\d+", cells[1]) if cells[0] == "問題" and len(cells) >= 4 else None
        if number and 1 <= int(number[0]) <= count:
            quote = _flat(cells[3]) if len(cells) >= 5 else ""
            doubt = "(查核抄的素材原句找不到,先自己核對再改)" if base and len(quote) >= 8 and "素材沒寫" not in quote and quote not in base else ""
            found.setdefault(int(number[0]), []).append(f"「{cells[2][:40]}」{'｜'.join(cells[3:])[:200]}{doubt}")
    # 列了問題卻讀不出來時,不可因為結尾寫「其餘沒有發現問題」就當成沒事
    if not found and (re.search(r"問題\**\s*[｜|]", str(text or ""))
                      or not _FINE.search(str(text or ""))):
        raise Failed(f"check:unreadable:{str(text or '').strip()[:40]}")
    return found


# ---------- 潤稿 ----------

POLISH = """
═══ 你的工作:潤稿 ═══
你是總編。看完整份草稿,只改需要改的那幾則:
1. 「查核問題」列出的每一則都要改對;素材沒有依據的部分刪掉那半句,不要換個說法留著。
2. 兩則說法互相矛盾時,改掉證據較弱的那一則。
3. 文字只改這幾種,其餘不要動:
   - 句子太長、一句塞好幾件事 → 斷成幾句。第一句不是今天的新事實 → 把新事實移到最前面。
   - 句子換一天、換一家公司也成立 → 刪掉,或補上素材裡今天才有的數字。
   - 用一個指數的漲跌解釋市場心情 → 只寫漲跌,不寫原因。
   - 「A 而非 B」:沒有人會誤以為是 B,就只留 A。
   - 專有名詞第一次出現沒有白話 → 補半句,不超過 12 字。
   - 同一個數字前面寫過 → 這裡只寫它的新意義。
4. 「七」缺了標籤時,照原本的順序補上那一格,內容只能用素材裡的事實。
不可加入草稿與素材裡沒有的事實或數字;每一則保留原本的格式、標籤、標題寫法、[媒體名][N編號] 與分級標示。
輸出方式:每一則要改的,先寫一行【則號】,下一行起是改好的整則。不用改的不要輸出。用繁體中文。全部不用改就輸出:不用改
"""


# ---------- 結論 ----------

CLOSE = """
═══ 你的工作:寫結論 ═══
正文已經定稿(見上)。只寫「十一、我的明確立場」與「十二、一句話總結」兩段,照各自規格,標題行照抄段名。
導言與兩個判斷只能用正文已經出現的事件與行情資料的數字;標題寫主軸,不可比正文更肯定,也要含今天才有的人、事或日期:把日期換掉還成立的標題不合格。
標題與導言是整封信最先讀到的字:法案、機構的英文縮寫不能單獨出現,標題寫中文意思(「晶片管制法案」),導言第一次提到時寫中文名稱。
「反面證據」要寫會讓這個判斷看錯的事實;和判斷同方向的(判斷說上檔有限,又寫市場脆弱)不算反面。統計指標不寫英文名稱與 σ。
導言第一句寫發生什麼,第二句寫它和下一件會發生的事有什麼關係。
標題寫了美股或台股為什麼漲跌,而「收盤報導列出的原因」不只一個時,標題只寫漲跌,原因放導言並列全。
標題是一句通順的白話,沒讀過前幾封信的人也看得懂:不自己造詞(「單點撐盤」要寫成「漲點幾乎全來自台積電」),不把兩個相反的說法疊在一起(「沒有更鷹卻更久」)。
前一個交易日寫「昨天」或日期,不寫「前日」。
寫「集中、擴散不足、普漲」之前,先看上漲與下跌家數、類股漲跌:多數個股都漲時,不可寫成只有某一類在漲。
亮了好幾天的警示不是今天的根據,導言不寫,最多在反面證據或看錯的條件用一句帶過;本報自己的開盤預估也不能證明「市場已經反映」。
從 `## 十一、我的明確立場` 開始輸出,不要其他說明。
"""


CLOSE_CHECK = """
═══ 你的工作:核對結論 ═══
上面的結論已逐句編號。只查事實,不查文筆,也不評論看法對不對。每一句先到正文、行情資料或素材找出原句,再比對四件事:
1. 誰:買超賣超、主導、領漲、宣布的主體,和資料是同一個嗎?
2. 何時:已經發生、還是計畫或預告?先後對嗎?台股收盤在前、美股在後,隔夜美股不能解釋前一天的台股;夜盤收盤以後才出現的消息,不可寫成夜盤已反映。
3. 多少:方向、數字、單位、期間(單日、5 日、20 日)一樣嗎?
   「集中、擴散不足、普漲」這類說法,要和上漲下跌家數、類股漲跌一致。
4. 多肯定:資料寫計畫、可能、將,結論不可以寫成已經、確定、必須。
找得到原句能證明結論寫錯才列,用繁體中文,一個錯一行:
更正｜句號｜資料原句(照抄 10～60 字)｜改好的整句(只改錯的地方,不加新事實)
全部正確就只輸出:沒有問題
"""


def _pieces(text: str) -> list:
    """結論拆成片段(偶數格是文字、奇數格是標點或換行),接回去一字不差。"""
    return re.split(r"([。｜\n]+)", text)


def numbered(text: str) -> str:
    return "\n".join(f"【{i // 2 + 1}】{p.strip()}" for i, p in enumerate(_pieces(text))
                     if i % 2 == 0 and len(p.strip()) >= 8 and not p.lstrip().startswith(("#", ">")))


#: 一個數字(連正負號與千分位)或一個字;數字後面的逗號不算進數字。「S&P500-0.90%」的負號要留著,只有日期的「-」不算
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_FIGURE = r"[+-]?\d+(?:,\d{3}(?!\d))*(?:\.\d+)?"
_TOKEN = re.compile(_FIGURE + r"|[^\W\d_]")
_DATED = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d+(?:\s*[年月日時分](?!增|減)|[/:]\d+)+")
#: 只認整個漲跌詞,不認單字:「高通」的高、「多家」的多都不是方向(外審 PR #137)
_MOVE = re.compile(r"(?P<d>跌|減|降|下滑|[收走]低|走弱|收黑|回落|重挫|賣超|淨賣|淨空|空單|負|萎縮|縮小|縮減|衰退|低於)|"
                   rf"(?P<u>漲|增|升|[收走]高|走強|收紅|反彈|買超|淨買|淨多|多單|擴大|成長|高於)|(?P<n>{_FIGURE})")


def _half(text: str) -> str:
    """正負號統一成半形,日期的「-」換成空白。"""
    return _ISO.sub(r"\1 \2 \3", re.sub("[−－](?=\\d)", "-", re.sub("＋(?=\\d)", "+", str(text or ""))))


def _tokens(text: str) -> list:
    """比對用的字與數字:標點不算,簡體先轉繁體(素材是簡體、回覆已轉繁體時仍對得上);正負號與小數點要留著,不然「-0.90%」和「+0.90%」會被當成同一句(外審 PR #136)。"""
    return [p.replace(",", "") for p in _TOKEN.findall(_half(simplified_free(text)))]


def _flat(text: str) -> str:
    """原句漏寫「+」仍算照抄;少了「-」就不是同一個數字。"""
    return "".join(f" {p.lstrip('+')} " if p[-1].isdigit() else p for p in _tokens(text))


def _signs(text: str) -> dict:
    """數字 → 方向:有正負號就照寫;沒有就看同一個分句裡、數字前面最近的漲跌詞(小寫 u、d);沒有漲跌詞是空字串。"""
    out: dict = {}
    for clause in re.split(r"[，。；、｜|\n]|,(?!\d{3}(?!\d))", _DATED.sub(" ", text)):
        near = ""
        for m in _MOVE.finditer(_half(clause)):
            near = near if m["n"] else m.lastgroup or ""
            if m["n"]:
                out.setdefault(m["n"].lstrip("+-").replace(",", ""), set()).add(m["n"][0] if m["n"][0] in "+-" else near)
    return out


def _spans(quote: str, sources: str) -> str:
    """資料裡和原句相同的每一段,正負號照資料;原句漏抄的「+」從這裡找回來(外審 PR #137)。"""
    want, have = [t.lstrip("+") for t in _tokens(quote)], _tokens(sources)
    bare = [t.lstrip("+") for t in have]
    return "，".join(" ".join(have[i:i + len(want)]) for i in range(len(bare) - len(want) + 1)
                    if bare[i] == want[0] and bare[i:i + len(want)] == want)


def _same_direction(new: str, said: str, sources: str, old: str) -> bool:
    """原句寫 -0.90%,改好的句子不可以變成 +0.90% 或「上漲 0.90%」;反過來也一樣。原句沒提到的數字,方向要和舊句相同。
    資料有正負號而新句看不出方向時也不改:保留原句比猜對方向安全(外審 PR #137 第三輪)。"""
    quoted, exact, before = _signs(said), _signs(_spans(said, sources)), _signs(old)
    for number, wrote in _signs(new).items():
        known = {s for s in exact.get(number, set()) if s in ("+", "-")} or (quoted if number in quoted else before).get(number, set()) - {""}
        if len(known) != 1:
            continue
        fits = {"-", "d"} if known & {"-", "d"} else {"+", "u"}
        if not wrote <= fits | ({""} if known & {"d", "u"} else set()):      # 「投信買超 134 張」→「投信只有 134 張」沒有改方向
            return False
    return True


def _open_marks(text: str) -> tuple:
    """括號與粗體沒收尾的數量;換句前後要一樣,信上才不會剩半個括號。"""
    return tuple(text.count(a) - text.count(b) for a, b in ("（）", "「」", "()")) + (text.count("**") % 2,)


def correct_closing(text: str, reply: str, sources: str) -> tuple[str, int, int]:
    """照核對結果改結論:原句真的在資料裡、沒有帶進新數字才換。回 (結論, 改了幾句, 擋下幾句)。"""
    parts, base, used, refused = _pieces(text), _flat(sources), 0, 0
    for raw in str(reply or "").splitlines():
        cells = _cells(raw)
        number = re.search(r"\d+", cells[1]) if cells[0] == "更正" and len(cells) >= 4 else None
        at = (int(number[0]) - 1) * 2 if number else -1
        if not 0 <= at < len(parts):
            continue
        # 結論已在「｜」切開,改好的句子不會有「｜」;素材的原句常有,所以最後一格才是改好的句子(外審 PR #136)
        old, said, new = parts[at], "｜".join(cells[2:-1]), re.sub(r"^\s*[-•]\s+", "", cells[-1]).strip("。 ")
        quote, body = _flat(said), re.sub(r"^\s*[-*•]\s+", "", old).strip()
        if new[:1] + new[-1:] == "「」" and new.count("「") == 1 and body[:1] != "「":
            new = new[1:-1]
        fine = (len(quote) >= 8 and quote in base and len(body) >= 8 and "立場" not in body and not body.startswith(("#", ">"))
                and new != body and _open_marks(new) == _open_marks(body) and not _LEAK.search(new)
                and "\n" not in new and _numbers(new) <= _numbers(old) | _numbers(said) and _same_direction(new, said, sources, body)
                and 0.4 * len(body) <= len(new) <= 1.6 * len(body) + 10)
        if fine:
            parts[at] = old.replace(body, new)
        used, refused = used + fine, refused + (not fine)
    return "".join(parts), used, refused
