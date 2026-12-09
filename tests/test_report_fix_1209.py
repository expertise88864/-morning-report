"""12-04 實信品質告警:「WTI 原油單日下跌 3.14% 至每桶 84.26 美元 [本報總經表]」
被判「沒有附新聞編號」—— 數字來自信內總經指標,和本報類股統計同類。"""
from test_report_fix_1123 import QUOTES, _audit


def test_macro_table_label_counts_as_a_house_source():
    for label in ("[本報總經表]", "（本報總經指標）"):
        _, report = _audit(f"**半導體類股**：成交 3,579 億元 {label}。", QUOTES)
        assert report["failed"] == 0, label


def test_macro_table_label_still_checks_the_numbers():
    out, report = _audit("**半導體類股**：成交 4,000 億元 [本報總經表]。", QUOTES)
    assert report["failed"] == 1 and "4,000 億元（未核實）" in out
