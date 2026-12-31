"""分份跑測試的工具:不能少跑,也不能把失敗說成通過。"""
import time
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

import pytest
import yaml

from tools import ci_tests as ct


def _repo(tmp_path, **files):
    (tmp_path / "tests" / "sub").mkdir(parents=True)
    (tmp_path / "pytest.ini").write_text("[pytest]\ntestpaths = tests\njunit_family = legacy\n", encoding="utf-8")
    for name, body in files.items():
        (tmp_path / "tests" / f"{name.replace('__', '/')}.py").write_text(body, encoding="utf-8")
    return tmp_path


OK = "def test_a():\n    pass\n\ndef test_b():\n    pass\n"


def test_every_real_test_file_lands_in_exactly_one_part():
    files = ct.test_files()
    on_disk = [p for p in (ct.ROOT / "tests").rglob("*.py") if p.name.startswith("test_") or p.name.endswith("_test.py")]
    assert len(files) == len(on_disk) > 300
    for parts in (1, 3, 12, 5000):
        got = Counter(f for part in ct.split(files, parts) for f in part)
        assert got == Counter(files)


def test_parts_are_about_the_same_weight():
    parts = ct.split(ct.test_files(), 12)
    loads = [sum((ct.ROOT / f).stat().st_size for f in part) for part in parts]
    assert max(loads) < 1.5 * min(loads)


def test_all_passing_is_success_and_the_merged_report_has_every_case(tmp_path):
    root = _repo(tmp_path, test_one=OK, test_two=OK, sub__test_three=OK)
    assert ct.main(["x", f"--junitxml={tmp_path / 'r.xml'}"], root, workers=2) == 0
    cases = list(ET.parse(tmp_path / "r.xml").getroot().iter("testcase"))
    assert len(cases) == 6 and all(c.get("file") for c in cases)


@pytest.mark.parametrize("bad", ["def test_x():\n    assert False\n", "import nothing_like_this\n", "def test_x(:\n", "import os\nos._exit(0)\n", "X = 1\n",
                                 "import pytest\n@pytest.fixture\ndef f():\n    raise ValueError\ndef test_x(f):\n    pass\n"])
def test_any_kind_of_failure_fails_the_whole_run(tmp_path, bad, capfd):
    root = _repo(tmp_path, test_one=OK, test_two=OK, test_bad=bad)
    for workers in (1, 2):
        assert ct.main(["x", f"--junitxml={tmp_path / 'r.xml'}"], root, workers=workers) == 1
    assert "失敗:" in capfd.readouterr().out


def test_a_file_without_tests_is_caught_beside_passing_files(tmp_path):
    root = _repo(tmp_path, test_one=OK, test_empty="X = 1\n")
    problem = ct.run_part(1, [f"tests/{n}.py" for n in ("test_one", "test_empty")], tmp_path, root)
    assert "test_empty" in problem and "test_one" not in problem


def test_a_stuck_part_is_named(tmp_path):
    root = _repo(tmp_path, test_stuck="import time\ndef test_x():\n    time.sleep(60)\n")
    assert "超過" in ct.run_part(3, [f"tests/{'test_stuck'}.py"], tmp_path, root, seconds=3)


def test_skipped_and_inherited_tests_count_as_run(tmp_path):
    root = _repo(tmp_path, base="class Base:\n    def test_x(self):\n        pass\n", test_skip="import pytest\n@pytest.mark.skip\ndef test_x():\n    pass\n",
                 test_child="from base import Base\nclass TestChild(Base):\n    pass\n")
    assert ct.main(["x", f"--junitxml={tmp_path / 'r.xml'}"], root, workers=1) == 0


def test_a_parent_class_file_that_collects_nothing_is_not_hidden_by_its_child(tmp_path):
    root = _repo(tmp_path, test_base="class Base:\n    def test_x(self):\n        pass\n", test_child="from test_base import Base\nclass TestChild(Base):\n    pass\n")
    problem = ct.run_part(1, [f"tests/{n}.py" for n in ("test_base", "test_child")], tmp_path, root)
    assert "test_base" in problem and "test_child" not in problem


def test_a_module_skipped_as_a_whole_counts_as_run(tmp_path):
    root = _repo(tmp_path, test_one=OK, test_off="import pytest\npytest.skip('x', allow_module_level=True)\n")
    assert not ct.run_part(1, [f"tests/{n}.py" for n in ("test_one", "test_off")], tmp_path, root)


def test_later_parts_share_the_total_limit(tmp_path, capfd):
    slow = "import time\ndef test_x():\n    time.sleep(60)\n"
    root = _repo(tmp_path, test_one=slow, test_two=slow, test_three=slow)
    began = time.monotonic()
    assert ct.main(["x", f"--junitxml={tmp_path / 'r.xml'}"], root, workers=1, total_seconds=4) == 1
    said = capfd.readouterr().out
    assert time.monotonic() - began < 30 and "第 1 份超過" in said and "第 2 份沒有跑" in said and "第 3 份沒有跑" in said


def test_no_test_files_and_wrong_usage_fail(tmp_path):
    assert ct.main(["x", f"--junitxml={tmp_path / 'r.xml'}"], _repo(tmp_path), workers=1) == 1
    assert ct.main(["x"]) == 2


def test_the_part_limit_is_shorter_than_the_job_limit():
    job = yaml.safe_load((Path(ct.ROOT) / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"]["test"]
    assert job["timeout-minutes"] == 20 and ct.PART_SECONDS < ct.TOTAL_SECONDS <= (20 - 5) * 60
    assert "python -m tools.ci_tests --junitxml=pytest-report.xml" in [str(s.get("run", "")).strip() for s in job["steps"]]
