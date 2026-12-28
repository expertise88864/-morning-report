"""漲跌的原因要寫出是誰說的(2026-12-28 使用者同意)。

12/14～12/27 有 12 句直接講「為什麼漲跌」,12 句都沒寫是誰的說法;12/16 把過程(買盤湧入)寫成「主因」,
當天報導其實列了四個可能原因。模型照 `WRITING` 寫,程式用 `unsourced` 找沒寫出處的句子交給潤稿。
"""
from __future__ import annotations

import re

WRITING = """
## 漲跌的原因（所有段落共用）
講大盤、類股或個股「為什麼漲跌」時：
1. 要有當天新聞明寫這個原因，句子裡寫出是誰說的（媒體、公司或具名機構），例如「中央社引述某某投顧」。
2. 新聞給了兩個以上原因，就說有幾個，不可自己挑一個寫成「主因」。
3. 找不到新聞講原因，就寫「目前沒有報導說明原因」，不要用同一天的其他消息去湊。
4. 台股白天的漲跌，不可以用當晚才開盤的美股解釋。
「誰買賣了多少」是資金流向，不是原因；可以寫，但不可寫成「主因是外資買超」。
"""
_MOVE = r"(?:上漲|下跌|大漲|大跌|收漲|收跌|走高|走低|重挫|反彈|急漲|急跌|走強|走弱|回落|拉回|漲|跌)"
_CAUSE = re.compile(r"主因|原因是|歸因於|(?:受|因|由於)[^，。；]{2,30}(?:影響|激勵|拖累|帶動|推升|壓抑|而)" + _MOVE + r"?|(?:激勵|拖累|帶動|推升)[^，。；]{0,12}" + _MOVE)
_PRICE = re.compile(_MOVE + r"[^。；]{0,10}\d+(?:\.\d+)?\s*(?:%|％|點|元)|\d+(?:\.\d+)?\s*(?:%|％)[^。；]{0,4}" + _MOVE)
_SAYS = re.compile(r"引述|報導|指出|表示|認為|歸因|分析|整理|解讀|統計|稱|說[，：法]")
#: 括號或書名號裡要是媒體名;「（財報）」「《晶片法案》」不是出處
_NAMED = re.compile(r"目前沒有報導|[（(《][^）)》]*(?:中央社|法新社|美聯社|共同社|韓聯社|新華社|通訊社|(?:[日時晚早]|聯合|電子|科技新)報(?![價告酬名導表備到])|報橘|新聞(?!稿)|鉅亨|路透|彭博|"
                    r"華爾街見聞|經濟學人|財訊(?!息)|商周(?!期)|商業周刊|天下雜誌|CNBC|Reuters|Bloomberg|Yahoo|DIGITIMES|MoneyDJ)[^）)》]*[）)》]", re.I)
#: 不算「誰」:泛稱、行情本身、時間與連接詞。去掉之後沒有剩下名字,就是沒寫出處。
_NOBODY = re.compile(r"市場人士|市場派|市場|分析師|分析|法人|外資|投信|自營商|外界|業界|業內|專家|投資人|媒體|各界|有人|人士|消息|觀察|普遍|一般|多數|部分|"
                     r"加權|大盤|指數|費半|台股|美股|個股|股價|走勢|盤勢|昨日|昨天|今日|今天|當天|早盤|盤中|尾盤|收盤|"
                     r"根據|依據|據|則|也|都|並|而|主要|主因|原因|被|可|的|是|有|對此|其中|不過|但|[\d\s.,%％、:：/()（）-]")
_IF = re.compile(r"若|如果|可能|或許|恐|？|\?")


def _attributed(sentence: str) -> bool:
    """有沒有寫出是哪家媒體、公司或機構說的;「分析師認為」「歸因於」這種沒有名字的不算。"""
    if _NAMED.search(sentence):
        return True
    for said in _SAYS.finditer(sentence):
        who = re.split(r"[，；]", sentence[:said.start()])[-1]
        if not re.search(_MOVE, who) and len(_NOBODY.sub("", who)) >= 2:
            return True
    return False


def unsourced(text: str) -> list[str]:
    """寫了漲跌與原因、卻沒寫是誰說的句子。條件句不算。"""
    out = []
    for sentence in re.split(r"[。；\n]", re.sub(r"\[[^\]\n]*\](?:\([^)\n]*\))?", "", str(text or ""))):
        if _CAUSE.search(sentence) and _PRICE.search(sentence) and not _attributed(sentence) and not _IF.search(sentence):
            out.append(sentence.strip(" -*·｜")[:60])
    return out


def notes(text: str) -> list[str]:
    return [f"「{s[:30]}…」講了漲跌的原因卻沒寫是誰說的;補上素材裡說這個原因的媒體或機構名稱(「分析師」「市場」不算),素材沒有就改寫「目前沒有報導說明原因」" for s in unsourced(text)[:1]]
