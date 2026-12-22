"""台積電價格防線不得改掉別家公司的正確金額(2026-12-22 實信;`llm_postprocess._is_tsmc_price`)。"""
import pytest

import llm_postprocess as lp

MID = {"mid": 2212.36}


@pytest.mark.parametrize("line", [
    # 四封實信被改錯的句子(金額還原成新聞原文)
    "**環球晶（6488，全球第三大矽晶圓廠）**：通過 5 億美元私募可轉換公司債，由美光全額認購、轉換價不低於 900 元、"
    "溢價約七成。矽晶圓漲價會墊高 2330 的晶圓成本。[A 級・信心:中]",
    "**穩懋（3105，砷化鎵 PA 與光通訊元件廠）**：EPS 4.55 元；外資目標價調高近 700 元、評等升至優於大盤。"
    "AI 資料中心需求與台積電先進製程同步。",
    "**台積電（2330，全球最大晶圓代工廠）**：外溢訂單的主要承接者是日月光投控（3711，全球最大封測廠），"
    "花旗給出 908 元目標價。",
    "**欣興（3037，ABF 載板龍頭）**：昨日股價漲停 710 元、投信連四買。ABF 需求跟著台積電 CoWoS 走。",
    # 名稱沒有代號
    "台積電擴產帶動日月光，目標價 908 元",
    "**矽晶圓報價**：台積電成本上升。轉換價不低於 900 元。",
    # 台積電自己的漲跌額與股利不是股價
    "台積電昨日重挫 230 元，收在 2,215 元",
    "台積電全年股利 300 元",
    # 後面才提到台積電
    "某廠轉換價 900 元，台積電是最大客戶",
])
def test_other_companies_and_non_price_amounts_stay(line):
    assert lp._sanitize_llm_2330_prices(line, MID) == line


@pytest.mark.parametrize("line,gone", [
    ("2330 守穩 430 元為強，跌破 425 元轉弱", ("430", "425")),
    ("**台積電（2330，全球晶圓代工龍頭）**：延續法說行情。今日先看 430 元能否守住。", ("430",)),
    ("本報解讀：台積電公布財報。目標價上看 500 元。", ("500",)),
    ("**結論**：台積電 (ADR) 換算後守穩 430 元", ("430",)),
])
def test_adr_dollar_price_is_still_corrected(line, gone):
    out = lp._sanitize_llm_2330_prices(line, MID)
    assert "2212 元" in out and not any(f"{g} 元" in out for g in gone), out


def test_malformed_number_of_another_company_is_masked_not_replaced():
    line = "**環球晶（6488，矽晶圓廠）**：目標價 1,2345 元，台積電是客戶"
    out = lp._sanitize_llm_2330_prices(line, MID)
    assert "2212" not in out
    assert "(數值異常已略)" in lp._mask_malformed_numbers(out)
