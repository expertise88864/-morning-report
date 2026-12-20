# -*- coding: utf-8 -*-
"""品質告警信:**產出者自己**在收尾判定之後發出的那一封。

**為什麼不是由看門狗發**(2026-08-31 外審 P1,completion race):
看門狗可能在主班**還在跑**的時候啟動 —— 它讀到的 manifest 是舊的,
看不到「這班最後 Luna 會失敗」。08/31 那班正是 20 → 12 → 2 條駁回,
直到三十多分鐘的執行接近尾聲才確定落回 legacy。而晨報自己的
`alert-on-failure` 只看 job 成敗,「信寄出去了但落回 legacy」在它眼中
是成功 —— 那種缺陷可能整天沒有人知道。

**為什麼要獨立 job**:品質有瑕疵**不等於**晨報沒寄出。讓品質判準把
`send-report` 變紅,失敗告警就會說「晨報未寄出,收件人可能沒收到信」
—— 誤報比沒有告警更糟(批#93 修過同型的一次)。所以
`send-report` 保持綠、把結果寫成 job output,由這裡消費。

收件人走**品質信箱**(維運訊號與晨報本體分流,使用者 2026-08-13 指定);
沒設就退回主收件人 —— 告警不可斷。
"""
import datetime as dt
import os
import smtplib
import ssl
import sys
from email.message import EmailMessage

TPE = dt.timezone(dt.timedelta(hours=8))


def _observe_only(detail: str) -> bool:
    """只有觀察期的證據核對時,信其實是完整的(11-07 告警信寫「有段落沒跑成」,但什麼都沒刪)。"""
    import re
    keys = re.findall(r"\[(?:defect|degraded)\]\s+(\S+)", detail or "")
    return bool(keys) and set(keys) == {"legacy_evidence_unverified"} and "未刪除" in (detail or "")


def build_message(detail: str, run_url: str, now: dt.datetime,
                  *, assessor_failed: bool = False) -> EmailMessage:
    """告警信本體(純函式,好測)。

    **兩種訊息要分得開**(2026-09-01 r3 外審):

      A 判準說話了 —— 「信寄出了,但有段落沒跑成」,detail 就是那幾條。
      B 判準自己壞了 —— 「信寄出了,但品質狀態不明」。這時 detail
        很可能是空的(結果根本沒寫出來),而**不能因為沒有 detail 就
        說今天沒事** —— 那正是最需要有人去看一眼的情形。
    """
    if assessor_failed:
        msg = EmailMessage()
        msg["Subject"] = (f"[晨報品質] {now:%Y-%m-%d %H:%M} "
                          "品質自評本身失敗,今天的品質狀態不明")
        msg.set_content(chr(10).join([
            "晨報寄出去了,但**品質自評這一步自己失敗** —— 今天的信有沒有",
            "段落沒跑成,現在沒有人知道。",
            "",
            "常見原因:判準結果寫不進 GITHUB_OUTPUT(傳送通道失效)、",
            "manifest 解析失敗、判準本身拋例外。",
            "",
            "判準結果(可能是空的,因為它沒能寫出來):",
            (detail or "(無)").strip(),
            "",
            "請直接看執行紀錄裡那一步的 error annotation:",
            run_url,
        ]))
        return msg
    msg = EmailMessage()
    observe = _observe_only(detail)
    msg["Subject"] = (f"[晨報品質] {now:%Y-%m-%d %H:%M} "
                      + ("證據核對有疑點,內容未刪除" if observe else "信寄出了,但有段落沒跑成"))
    body = [
        "晨報寄出去了,內容完整。證據核對在觀察期,下面幾條只記錄、沒有刪除,",
        "請看是數字真的有問題,還是核對誤判。判準見 `run_quality.assess()`。",
    ] if observe else [
        "晨報跑起來也寄出去了,但**有段落沒跑成** —— 收件人今天",
        "拿到的比它該有的樣子少。判準見 `run_quality.assess()`。",
    ]
    body += [
        "",
        (detail or "").strip(),
        "",
        "這封信由**產出者自己**在收尾時判定後發出(不是看門狗事後補的)",
        "—— 看門狗可能在本班還在跑的時候啟動,那時看不到最後的結果。",
        "",
        "severity 的差別:",
        "  defect   —— 程式或接線壞了(例:特化輸出被自己的驗證擋下、",
        "               信超過 09:00 才寄出、昨日觀點沒存下來)",
        "  degraded —— 讀者今天少拿到東西,但可能是外部因素",
        "",
        f"執行紀錄:{run_url}",
    ]
    msg.set_content("\n".join(body))
    return msg


def send(msg: EmailMessage) -> bool:
    """寄到品質信箱(沒設就退回主收件人)。缺憑證回 False;寄信失敗照樣拋出(告警寄不出去要紅)。

    `tools/podcast_alert.py` 共用這一段,收件人與「不印位址」的規則只有一份。"""
    user = os.environ.get("GMAIL_USER", "")
    pwd = os.environ.get("GMAIL_APP_PASSWORD", "")
    to = (os.environ.get("QUALITY_RECIPIENT", "").strip()
          or os.environ.get("RECIPIENT", "").strip() or user)
    if not (user and pwd and to):
        print("[quality] 缺少寄信憑證,無法告警", file=sys.stderr)
        return False
    msg["From"], msg["To"] = user, to
    with smtplib.SMTP("smtp.gmail.com", 587) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(user, pwd)
        smtp.send_message(msg)
    return True


def main() -> int:
    msg = build_message(os.environ.get("QUALITY_DETAIL", ""),
                        os.environ.get("RUN_URL", ""),
                        dt.datetime.now(TPE),
                        # 崩潰 = 這一步跑失敗了**而且**沒有留下完成標記。
                        # 只看退出碼會把「判準正常指出 defect」誤報成
                        # 「品質狀態不明」(r3 外審第二輪)。
                        assessor_failed=(
                            os.environ.get("QUALITY_STEP_OUTCOME", "").strip()
                            == "failure"
                            and os.environ.get("QUALITY_ASSESSED", "").strip()
                            != "true"))
    if not send(msg):
        return 1
    # **不印收件者位址**(全案審查 DL-2):`QUALITY_RECIPIENT` 走
    # `secrets.QUALITY_RECIPIENT || vars.QUALITY_RECIPIENT`,而 GitHub
    # **不遮蔽 repo variable** —— 沒設成 secret 的日子,個人信箱會明文出現
    # 在公開 repo 的 Actions log。`morning_report.send_email` 早就立了這條
    # 規則(它只印收件者**人數**),看門狗的 Alert 也只印「告警信已寄出」;
    # 這裡是同一條防線上唯一沒裝的一格。
    print("[quality] 已寄出品質告警")
    return 0


if __name__ == "__main__":
    sys.exit(main())
