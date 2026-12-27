"""這則新聞最近兩週寫過沒有、當時怎麼說(2026-12-27 使用者同意:沒有新事實的舊聞退出三大重點)。

12/26 的三大重點第 2 則(輝達以租代售)是 12/10 的事,12/14、12/15、12/23 都寫過,而且結論前後相反。
`news_slots.Told` 要有相同數字才算重複,擋不到這種。這裡只標「〔12/14 已寫〕」並附當時那句話,不刪新聞;
要不要放三大重點由總編依有沒有新事實決定。純函式,只讀存檔。
"""
from __future__ import annotations

import collections
import datetime as dt
import gzip
import math
import re

import report_polish
import week_themes

DAYS, SHARE, WORDS = 14, 0.42, 5
#: 這一班標過的新聞(物件識別碼 → 標記);分工寫稿的撰稿與查核也要看得到當時那句話。
SAID: dict = {}
RULE = ("- 標〔M/D 已寫〕的新聞,本報那天寫過同一件事(後面附當時那句話)。要有**當時沒有的新事實**(新數字、新決定、新的當事人說法)才能放進「七、昨夜三大重點」;"
        "只有新的評論或整理稿,就改放「七之四、敘事變化」,並寫明哪一天寫過、當時怎麼說。\n"
        "- 這次的結論和當時相反時,要寫出「M/D 說…,現在改為…,因為…」,不可以當成新消息直接換一個說法。\n")


#: 同一件事、寫法完全不同(「以租代售」「只租不賣」):同一個主角加同一種少見的動作才算。
_ACTOR = re.compile(r"輝達|台積電|聯發科|鴻海|廣達|緯創|谷歌|微軟|蘋果|亞馬遜|特斯拉|三星|海力士|美光|英特爾|美超微|軟銀|博通|艾司摩爾|"
                    r"(?<![A-Za-z])(?:NVIDIA|TSMC|OpenAI|Anthropic|Google|Microsoft|Apple(?! Intelligence)|Meta|Amazon|Tesla|SpaceX|Samsung|hynix|"
                    r"Micron|Intel|Broadcom|ASML)(?![A-Za-z])", re.I)      # Intelligence、metal 不是公司
_ALIAS = {"nvidia": "輝達", "tsmc": "台積電", "谷歌": "google", "微軟": "microsoft", "蘋果": "apple", "亞馬遜": "amazon", "特斯拉": "tesla",
          "三星": "samsung", "海力士": "hynix", "美光": "micron", "英特爾": "intel", "博通": "broadcom", "艾司摩爾": "asml"}
_DEEDS = tuple(re.compile(p, re.I) for p in (r"以租代售|只租不賣|租賃|改租|出租|\bleas", r"走私|smuggl", r"分拆|拆分|spin-?off", r"裁員|layoff", r"召回|recall",
                                             r"罷工|strike by", r"換帥|接班|接任執行長|new CEO", r"私有化|下市"))


def _deeds(text: str) -> set:
    names = {_ALIAS.get(n.lower(), n.lower()) for n in _ACTOR.findall(text)}
    return {(name, i) for i, rule in enumerate(_DEEDS) if rule.search(text) for name in names}


class Archive:
    """近 `DAYS` 天寄出的信,一段一段比對。"""

    def __init__(self, letters: list):
        """`letters`:`[(日期, [段落])]`。"""
        self.rows = [(day, text, week_themes.tokens(text)) for day, texts in letters for text in texts]
        self.deeds = [_deeds(text) if len(text) < 700 else set() for _, text, _ in self.rows]
        self.index: dict = collections.defaultdict(list)
        for i, (_, _, words) in enumerate(self.rows):
            for word in words:
                self.index[word].append(i)

    def _weight(self, word: str) -> float:
        return math.log(1 + len(self.rows) / (1 + len(self.index.get(word, ()))))

    def find(self, title) -> tuple | None:
        """(第一次寫的日期, 最近一次寫的日期, 最近那句話);標題的字詞(罕見的權重高)要有四成以上出現在同一段。"""
        words = week_themes.tokens(title)
        total, shared = sum(map(self._weight, words)), collections.Counter()
        for word in words:
            for i in self.index.get(word, ()):
                shared[i] += self._weight(word)
        hits = [i for i, weight in shared.items() if weight >= SHARE * total and len(words & self.rows[i][2]) >= WORDS]
        mine = _deeds(str(title or ""))
        hits += [i for i, theirs in enumerate(self.deeds) if mine & theirs]
        if not hits:
            return None
        first = min(self.rows[i][0] for i in hits)
        last, text, _ = self.rows[max(hits, key=lambda i: (self.rows[i][0], shared[i]))]
        sentences = [s for s in re.split(r"(?<=[。；!？])", text) if s.strip()]
        best = max(sentences, key=lambda s: (bool(mine & _deeds(s)), sum(self._weight(w) for w in words & week_themes.tokens(s))))
        return first, last, best.strip()[:90]


def load(directory, today: dt.date, days: int = DAYS) -> list:
    """近兩週信件的段落 `[(日期, [段落])]`;存進當天資料,重播時還原得回來。"""
    letters = []
    for back in range(1, days + 1):
        path = directory / f"{today - dt.timedelta(days=back)}.html.gz"
        try:
            letters.append((today - dt.timedelta(days=back), report_polish.written(gzip.open(path, "rt", encoding="utf-8").read())))
        except (OSError, EOFError, UnicodeDecodeError):      # 缺一封就少比一天
            continue
    return letters


def mark(item: dict, archive: Archive | None) -> str:
    """接在新聞後面的標記;沒寫過就回空字串。"""
    found = archive.find(item.get("title")) if archive else None
    if not found:
        return ""
    first, last, said = found
    SAID[id(item)] = text = f"〔{first.month}/{first.day} 已寫" + (f"；{last.month}/{last.day} 又寫" if last != first else "") + f"：{said}〕"
    return text
