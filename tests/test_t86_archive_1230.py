"""法人逐日存檔:過去的日子只抓一次,存檔壞了或不完整就回頭抓。"""
from __future__ import annotations

import gzip
import json

import pytest

import t86_archive as arc

NAMES = ("證券代號", "證券名稱", "外陸資買賣超股數(不含外資自營商)", "外資自營商買賣超股數", "投信買賣超股數", "自營商買賣超股數", "自營商買賣超股數(自行買賣)")


def _rows(count=900, foreign="1,000"):
    return [dict(zip(NAMES, (str(1000 + i), "甲", foreign, "0", "-20", "3", "3"))) for i in range(count)]


@pytest.fixture(autouse=True)
def _live(monkeypatch):
    monkeypatch.setattr(arc, "_testing", lambda: False)


def _fetcher(rows):
    asked = []
    return asked, lambda day: asked.append(day) or rows


def test_a_closed_day_is_asked_once_and_keeps_the_same_numbers(tmp_path):
    asked, fetch = _fetcher(_rows())
    first = arc.rows("20261229", fetch, tmp_path, "20261230")
    again = arc.rows("20261229", fetch, tmp_path, "20261230")
    assert asked == ["20261229"] and len(again) == len(first) == 900
    assert {k: again[0][k] for k in again[0]} == {k: first[0][k] for k in again[0]} and len(again[0]) == 4


@pytest.mark.parametrize("rows,today", [(_rows(10), "20261230"), (_rows(foreign="0"), "20261230"), (_rows(foreign="--"), "20261230"), (_rows(), "20261229"), ([], "20261230")])
def test_an_unfinished_day_is_never_kept(tmp_path, rows, today):
    asked, fetch = _fetcher(rows)
    assert arc.rows("20261229", fetch, tmp_path, today) == rows == arc.rows("20261229", fetch, tmp_path, today)
    assert len(asked) == 2 and not list(tmp_path.iterdir())


def test_a_damaged_or_misfiled_archive_is_fetched_again(tmp_path):
    asked, fetch = _fetcher(_rows())
    arc.rows("20261229", fetch, tmp_path, "20261230")
    good = tmp_path / "2026-12-29.json.gz"
    (tmp_path / "2026-12-28.json.gz").write_bytes(good.read_bytes())       # 內容其實是 12/29
    good.write_bytes(good.read_bytes()[:-20])
    arc.rows("20261229", fetch, tmp_path, "20261230")
    arc.rows("20261228", fetch, tmp_path, "20261230")
    assert asked == ["20261229", "20261229", "20261228"]


def _broken_middle(good):
    raw = bytearray(good)
    raw[len(raw) // 2:len(raw) // 2 + 40] = b"\xff" * 40      # 檔頭與長度都對,中間壞掉:zlib.error
    return bytes(raw)


def _packed(columns, rows):
    return gzip.compress(json.dumps({"day": "20261229", "columns": columns, "rows": rows}).encode())


COLUMNS = ["證券代號", "外陸資買賣超股數(不含外資自營商)", "投信買賣超股數", "自營商買賣超股數"]


@pytest.mark.parametrize("damage", [_broken_middle, lambda _: _packed(COLUMNS, [[]] * 900), lambda _: _packed([None, 1, 2, 3], [["1101", "1", "1", "1"]] * 900),
                                    lambda _: gzip.compress(b"[]"), lambda _: b"not gzip"])
def test_any_kind_of_damage_is_fetched_again_and_repaired(tmp_path, damage):
    asked, fetch = _fetcher(_rows())
    arc.rows("20261229", fetch, tmp_path, "20261230")
    path = tmp_path / "2026-12-29.json.gz"
    path.write_bytes(damage(path.read_bytes()))
    with pytest.raises(ValueError):
        arc.read(path)
    assert len(arc.rows("20261229", fetch, tmp_path, "20261230")) == 900 and len(asked) == 2
    assert len(arc.read(path)) == 900      # 重抓之後存檔也修好了


def test_errors_reach_the_caller(tmp_path):
    def down(_):
        raise TimeoutError
    with pytest.raises(TimeoutError):
        arc.rows("20261229", down, tmp_path, "20261230")
