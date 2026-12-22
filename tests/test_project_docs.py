# -*- coding: utf-8 -*-
"""給人看的文件不可以悄悄過期(使用者 2026-12-22:讓接手工程師與審查者容易了解專案)。"""
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "tools"))

import gen_module_map as gm  # noqa: E402

DOCS = ("README.md", "docs/ARCHITECTURE.md", "docs/HANDOVER.md", "docs/MODULES.md")


def _read(name: str) -> str:
    return (_ROOT / name).read_text(encoding="utf-8")


def test_every_module_belongs_to_exactly_one_group():
    assert gm.problems() == []


def test_the_module_map_matches_the_module_docstrings():
    assert _read("docs/MODULES.md") == gm.render(), "請執行 python tools/gen_module_map.py"


def test_every_module_explains_itself_in_chinese():
    bad = [m for m in sorted(gm.modules())
           if not re.search(r"[\u4e00-\u9fff]{4}", gm.summary(_ROOT / f"{m}.py"))]
    assert bad == [], "模組說明的第一句請用中文寫出它負責什麼"


def test_development_notes_stay_out_of_the_map():
    assert gm._drop_dev_notes("公司名稱(使用者 2026-11-10:「核對(官方)資料」)對照") == "公司名稱對照"
    assert gm._drop_dev_notes("財務評分(9 分)") == "財務評分(9 分)"
    assert gm._drop_dev_notes("模組用途\uff08使用者 2026-12-22\uff09") == "模組用途"


def test_every_summary_is_a_complete_phrase():
    """說明的第一行要自成一句:換行切在括號中間時,地圖會出現半句話。"""
    texts = {m: gm.summary(_ROOT / f"{m}.py") for m in gm.modules()}
    assert [m for m, t in texts.items()
            if sum(map(t.count, "(\uff08")) != sum(map(t.count, ")\uff09"))] == []


@pytest.mark.parametrize("name", DOCS)
def test_document_links_point_at_real_files(name):
    base = (_ROOT / name).parent
    links = re.findall(r"\]\((?!https?://|#)([^)#]+)", _read(name))
    assert links
    assert [x for x in links if not (base / x).exists()] == []


@pytest.mark.parametrize("name", DOCS)
def test_documents_only_name_files_and_functions_that_exist(name):
    text = _read(name)
    files = set(re.findall(r"`([\w./-]+\.(?:py|yml|md))`", text))
    missing = [f for f in files if not ((_ROOT / f).exists() or (_ROOT / ".github/workflows" / f).exists())]
    assert missing == []
    source = _read("morning_report.py")
    assert [f for f in set(re.findall(r"`(_phase_\w+)`", text)) if f"def {f}(" not in source] == []


def test_the_architecture_page_lists_every_phase_in_order():
    source = _read("morning_report.py")
    pipeline = re.findall(r"_phase_\w+", source[source.index("_PIPELINE = ("):].split(")", 1)[0])
    assert re.findall(r"`(_phase_\w+)`", _read("docs/ARCHITECTURE.md")) == pipeline


@pytest.mark.parametrize("workflow", ["morning-report-b.yml", "report-watchdog-b.yml", "podcast-digest.yml"])
def test_the_readme_states_the_real_schedule(workflow):
    crons = re.findall(r'^\s+- cron: "(\d+) (\d+) \* \* \*"', _read(f".github/workflows/{workflow}"), re.M)
    assert crons
    row = next(x for x in _read("README.md").splitlines() if x.startswith(f"| `{workflow}`"))
    assert sorted(re.findall(r"\d\d:\d\d", row)) == sorted(f"{(int(h) + 8) % 24:02d}:{int(m):02d}" for m, h in crons)
