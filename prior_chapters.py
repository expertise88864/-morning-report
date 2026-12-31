"""在自己的新聞存檔裡找「同一件事以前的報導」(2026-12-31 第九輪研究,使用者同意)。

原本的 `news_memory.retrieve` 要主體與動作都對上才算,33 則重要新聞只替 1 則找到有用的舊報導;
改用 BM25(依關鍵詞稀有度排序)後是 22 則。但找到的有三成是錯的,所以這裡只負責「找」:
`first_seen` 給消息時鐘判斷價格交易過沒有,`chapters` 給撰稿模型當候選,用不用、對不對由後面決定。
純標準函式庫,不連網、不寫檔。
"""
from __future__ import annotations

import collections
import datetime as dt
import math
import re

import news_memory

_TPE = dt.timezone(dt.timedelta(hours=8))
_TAIL = re.compile(r"\s*[-|｜]\s*[^-|｜]{1,30}$")
_CJK, _LATIN = re.compile(r"[一-鿿]+"), re.compile(r"[A-Za-z][A-Za-z0-9&.\-]+")
_SAME = (("臺", "台"), ("特朗普", "川普"), ("澤連斯基", "澤倫斯基"), ("美聯儲", "聯準會"), ("美聯準會", "聯準會"), ("英偉達", "輝達"),
         ("荷莫茲", "荷姆茲"), ("霍爾木茲", "荷姆茲"), ("收益率", "殖利率"), ("導彈", "飛彈"))
#: 報價頁、彙整稿:什麼都沾到一點,不是哪一件事的報導
AUTO = re.compile(r"股價|走勢|同學會|即時新聞|權證|概念股|存股|爆料|怎麼買|股市行情|焦點股|盤前|盤後|早盤|要聞|晨報|晚報|早報|精選|一周|本周|星座|熱門話題|出售了價值")
#: 到處都有、不能當主角的詞
WEAK = frozenset("川普 普京 美國 中國 台灣 大陸 美軍 日本 市場 公司 今日 明年 今年 去年 億元 億美 美元 萬美 新聞 財經 經濟 科技 半導 導體 晶片 產業 投資 企業 全球 "
                 "國際 最新 首度 宣布 表示 指出 證實 影響 風險 警告 預期 大幅 可能 成長 下跌 上漲 創新 新高 開始 計畫 方案 部分 目標 目標價 標價 研究 解決 整體 恐怕 傳出".split())


def _norm(text) -> str:
    text = str(text or "")
    for a, b in _SAME:
        text = text.replace(a, b)
    return text


def _title(text) -> str:
    text = str(text or "")
    for _ in range(2):
        cut = _TAIL.sub("", text)
        text = cut if len(cut) >= 8 else text
    return _norm(text)


def _tokens(text: str) -> list[str]:
    out = [run[i:i + 2] for run in _CJK.findall(text) for i in range(len(run) - 1)]
    return out + [w.lower() for w in _LATIN.findall(text) if len(w) > 1]


def _body(item: dict) -> str:
    return _norm(item.get("excerpt") or item.get("summary") or "")[:300]


class Index:
    """`archive` 是 `news_memory.load` 的列;`wanted` 是今天要查的新聞。只替查詢用到的詞建索引,20 則約 2 秒。"""

    def __init__(self, archive: list, wanted: list):
        self.queries = [self._query(item) for item in wanted]
        need = {w for q in self.queries for w in q}
        self.rows, self.posts, self.long = [], collections.defaultdict(list), []
        for row in archive:
            when = news_memory.publication_time(row)
            if when is None or AUTO.search(str(row.get("title") or "")):
                continue
            a, b = _tokens(_title(row.get("title"))), _tokens(_body(row))
            at = len(self.rows)
            self.rows.append((when.astimezone(_TPE), frozenset(a), row))
            self.long.append(3 * len(a) + len(b))
            count = collections.Counter({w: 3 * n for w, n in collections.Counter(a).items() if w in need})
            count.update(w for w in b if w in need)
            for word, n in count.items():
                self.posts[word].append((at, n))
        self.mean = sum(self.long) / max(1, len(self.long))

    @staticmethod
    def _query(item: dict) -> collections.Counter:
        return collections.Counter(_tokens(_title(item.get("title"))) * 3 + _tokens(_body(item)[:250]))

    def _idf(self, word: str) -> float:
        n = len(self.posts.get(word, ()))
        return math.log(1 + (len(self.rows) - n + .5) / (n + .5))

    def scores(self, at: int) -> dict[int, float]:
        """第 `at` 則查詢對每一列的分數,除以「自己對自己」的分數:1 是同一篇,0 是無關。"""
        query, out = self.queries[at], collections.defaultdict(float)
        size = sum(query.values())
        own = 0.0
        for word, n in query.items():
            weight = (1 + math.log(n)) * self._idf(word)
            own += weight * n * 2.2 / (n + 1.2 * (.25 + .75 * size / max(1.0, self.mean)))
            for row, f in self.posts.get(word, ()):
                out[row] += weight * f * 2.2 / (f + 1.2 * (.25 + .75 * self.long[row] / self.mean))
        return {row: s / own for row, s in out.items()} if own else {}

    def nearest(self, at: int, floor: float = .125, share: float = .6) -> list[tuple[float, dt.datetime, dict]]:
        """夠像「同一件事」的報導,由早到晚。門檻用 2026-12-26～31 的 14 則深度解讀逐則看過後定的。"""
        got = self.scores(at)
        line = max(floor, share * max(got.values(), default=0))
        return sorted(((s, *self.rows[row][::2]) for row, s in got.items() if s >= line), key=lambda hit: hit[1])
