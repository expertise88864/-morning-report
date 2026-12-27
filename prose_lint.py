"""文風與「還沒完成寫成完成」的檢查(2026-12-28 第三輪研究)。

12/14～12/27 的 14 封信裡,「看不出量級」56 句、「傳導／量級／機制是」117 句、指向「上一條」27 句(至少 2 句指錯),
都是提示詞自己要求出來的;提示詞改掉之後,這裡把剩下的列給潤稿改。多餘的半句由程式直接刪。純文字,不碰網路。
"""
from __future__ import annotations

import re

_POINT = re.compile(r"(?:上|前|下)一(?:條|則)|與\s?[^，。；]{1,8}那條(?!路|航線)")
_MAGNITUDE = re.compile(r"(?:量級|幅度|金額)[^。；，]{0,14}(?:判斷不出|看不出|算不出|無法|還看不到|未知)"
                        r"|(?:看不出|判斷不出|算不出|無法(?:判斷|估算|估出|量化|推估|評估))[^。；，]{0,16}(?:量級|金額|影響|貢獻|幅度|多大)")
_CHAIN = re.compile(r"傳導|(?<!數)(?<![一二兩三]個)量級|(?:^|[，；：])機制(?:是|在)|(?:^|[，；：的])路徑是")
_WHETHER = re.compile(r"是否[^。]{2,60}?(?:以及|、|，|與)[^。，]{0,22}是否")
_STOCK = re.compile(r"硬幣(?:的)?兩面|一緊一鬆|雙面刃|一線機會|首當其衝|短空長多|成色|多了一個戰場|分水嶺|風向球|試金石|定心丸|護城河|底盤|重新定價")
_BACK = re.compile(r"(?:這|那)條線(?=[索，。]|與|被|是)|(?:^|[：，])\s*延續[^，。]{2,40}(?:這條線索?|的報導|的說法|的討論|報價線)[，。]")
_WATCH = re.compile(r"(?:^|[；。，])\**(?:觀察重點|後續要(?:看|盯)|(?:接下來|下一步)(?:要)?(?:看|盯))(?:的)?(?:是|在|：)?\s*([^。]+)")
_DATED = re.compile(r"\d|下週|本週|月底|年底|今晚|明天|週[一二三四五六日]|法說|簽署|表決|財報|會後|閉幕|聲明|會談")
_GIVEN = re.compile(r"((?:未(?:公布|揭露|給)|(?:缺(?!貨|口|工|水|電)|沒有)[^，。；]{0,12}(?:金額|數字|數量|時程|細節))[^，。；]{0,60})[，、]\s*(?:因此|所以|而且|暫|尚|還|目前|現階段)*\s*"
                    r"(?:[^，。；]{0,24}(?:量級|幅度|金額|貢獻))?[^，。；]{0,14}"
                    r"(?:判斷不出來?|看不出來?|算不出|無法(?:判斷|估算|量化|推估|估出))[^，。；]{0,30}(?=[。；，])")
#: 刪掉的那半句只能是「看不出量級」本身;帶數字、日期或「是否」的是另一件事,留著(外審 PR #136)
_EMPTY = re.compile(r"[^\d]*(?:量級|幅度|金額|影響|貢獻|多大)[^\d]*")
_CODE = re.compile(r"[（(]N(\d{1,3})[）)]")
_NODES = {2, 3, 4, 5, 6, 7, 10, 12, 16, 20, 22, 28}      # 「（N3）」是製程名稱,不是新聞編號
RULES = (
    (_POINT, "每則會重新排序、可能被刪,不可寫「上一條／某某那條」;直接寫出那件事的名字,兩件事沒有共同的公司、日期或數字就刪掉這半句"),
    (_MAGNITUDE, "刪掉「看不出量級」這類話,改寫缺的是哪個數字、哪一天會公布;兩者都不知道就整句刪"),
    (_CHAIN, "把「傳導／量級／機制是」換成白話:誰會多付錢、少收錢、晚交貨或多接單"),
    (_WHETHER, "「是否…以及…是否」只留最先會有答案的那一個,寫出日期或門檻"),
    (_STOCK, "刪掉套話「{0}」,直接寫比較的兩個事實"),
    (_BACK, "不寫「延續…這條線」;第一句先寫今天的新事實,前情移到第二句"),
)
#: 新聞說「送交簽署、尚待核准」,稿子寫「寫入法律、確定落地」
_LAW_DONE = re.compile(r"寫入法律|正式立法|完成立法|正式生效|確定落地|已生效|正式上路|成為法律")
_LAW_WAIT = re.compile(r"待.{0,8}簽|交由.{0,6}簽|送交.{0,8}簽|將簽|尚待|簽署後|等待.{0,6}簽署|預計.{0,6}簽|是否簽署|有待")
_HEDGED = re.compile(r"若|未|待|將|預計|簽署後|才|一旦|等於準備")
#: 標題寫成已經做了,內文卻還在計畫
_HEAD_DONE = re.compile(r"改以|改為|改採|改用|確定|正式|通過|簽署|生效|落地|上路|定案|寫入法律|禁止|取消|併購|收購|拿下")
_HEAD_SOFT = re.compile(r"將|擬|計畫|傳|可能|若|待|有望|研擬|考慮|評估|預計|？|未")
_PLAN = re.compile(r"計畫|擬|研擬|考慮|可能|傳出|據傳|知情|將於|將改|將簽|預計|有望|尚未|草案|尚待|待.{0,6}(?:簽署|核准|表決)|口頭")


def trim(text: str) -> str:
    """寄出前確定可以刪的:前半已經寫了缺什麼,後半又補一句「看不出量級」;還有漏出來的新聞編號。"""
    text = _CODE.sub(lambda m: m[0] if int(m[1]) in _NODES else "", str(text or ""))
    return _GIVEN.sub(lambda m: m[1] if _EMPTY.fullmatch(cut := m[0][len(m[1]):]) and not re.search("是否|能否", cut) else m[0], text)


def notes(text: str) -> list[str]:
    """這一則要潤稿改的寫法,每種一句。"""
    out = [why.format(m[0]) for pattern, why in RULES if (m := pattern.search(text))]
    if any(not _DATED.search(m[1]) for m in _WATCH.finditer(text)):
        out.append("最後一句沒有日期、門檻或事件;寫出來,寫不出就刪掉整句")
    return out


def unfinished(title: str, body: str, sources: str) -> list[str]:
    """還沒走完的程序寫成完成(12/22「正式寫入法律」、12/25「確定落地」、12/26 標題「改以租代售」)。"""
    out, waiting = [], _LAW_WAIT.search(sources)
    for sentence in re.split(r"[。\n]", f"{title}。{body}") if waiting else []:
        for m in _LAW_DONE.finditer(sentence):
            if re.search(r"法|案|令|規定", sentence) and not _HEDGED.search(sentence[max(0, m.start() - 12):m.end() + 6]):
                out.append(f"「{sentence.strip()[:40]}」把還沒完成的程序寫成已完成,素材是「{waiting[0]}」")
                break
    if title and _HEAD_DONE.search(title) and not _HEAD_SOFT.search(title) and (plan := _PLAN.search(body[:160])):
        out.append(f"標題「{title[:30]}」寫成已經發生,內文卻是「{body[max(0, plan.start() - 12):plan.end() + 12].strip()}」;標題要寫出還在計畫或等待")
    return out[:2]
