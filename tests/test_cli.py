"""The command itself: output, JSON and exit codes."""

import json

import pytest
from helpers import biggest_gap, look, make_1d, make_3d, make_shaper_3d

from lutdoctor import Lut, Table3D, load, save
from lutdoctor.cli import main
from lutdoctor.threedl import _swap_order


@pytest.fixture
def folder(tmp_path):
    save(make_3d(17), tmp_path / "good.cube")
    save(make_3d(8), tmp_path / "small.cube")
    (tmp_path / "broken.cube").write_text("LUT_3D_SIZE 2\n0 0 0\n")
    return tmp_path


@pytest.mark.parametrize("options", [[], ["--problems-only"]])
@pytest.mark.parametrize("args, code", [
    (["good.cube"], 0), (["small.cube"], 0), (["small.cube", "--strict"], 1),
    (["broken.cube"], 1), (["good.cube", "broken.cube"], 1),
    (["missing.cube"], 2), (["photo.png"], 2)])
def test_check_exit_codes(folder, monkeypatch, args, code, options, capsys):
    monkeypatch.chdir(folder)
    assert main(["check", *args, *options]) == code


def test_check_folder_as_json(folder, capsys):
    assert main(["check", str(folder), "--json"]) == 1
    results = json.loads(capsys.readouterr().out)
    assert [r["status"] for r in results] == ["broken", "ok", "warnings"]
    issue = results[0]["issues"][0]
    assert set(issue) == {"level", "code", "message", "line"}
    assert issue["code"] == "wrong-row-count"


def test_problems_only_keeps_details_and_totals(folder, capsys):
    assert main(["check", str(folder), "--problems-only"]) == 1
    text = capsys.readouterr().out
    assert "good.cube" not in text
    assert "broken.cube: BROKEN\n  error:" in text
    assert "small.cube: WORKS, BUT CHECK THIS\n  warning:" in text
    assert "3 files: 1 ok, 1 with warnings, 1 broken." in text


def test_problems_only_json_keeps_full_entries(folder, capsys):
    args = ["check", str(folder), "--json"]
    assert main(args) == 1
    results = json.loads(capsys.readouterr().out)
    assert main([*args, "--problems-only"]) == 1
    assert json.loads(capsys.readouterr().out) == [r for r in results if r["status"] != "ok"]


def test_problems_only_with_no_problems(tmp_path, capsys):
    save(make_3d(), tmp_path / "good.cube")
    save(make_shaper_3d(), tmp_path / "info.cube")
    args = ["check", str(tmp_path), "--problems-only"]
    assert main(args) == 0
    assert capsys.readouterr().out.strip() == "2 files: 2 ok, 0 with warnings, 0 broken."
    assert main([*args, "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_convert(folder, capsys):
    source, target = str(folder / "good.cube"), str(folder / "new.3dl")
    assert main(["convert", source, target]) == 0
    assert "Largest colour difference" in capsys.readouterr().out
    assert main(["convert", source, target]) == 2
    assert "--force" in capsys.readouterr().err
    assert main(["convert", source, target, "--force"]) == 0


def test_fix_commas(tmp_path):
    source, target = tmp_path / "broken.cube", tmp_path / "fixed.cube"
    original = ('TITLE "a,b 1,5 2,5"\n# 0,1 0,2 0,3\nLUT_3D_SIZE 2\n'
                + "".join(f"0,{i} 0,5 1,0\n" for i in range(8)))
    source.write_text(original)
    assert main(["check", str(source)]) == 1
    assert main(["fix", str(source), str(target)]) == 0
    assert source.read_text() == original
    fixed = target.read_text().splitlines()
    assert fixed[0] == 'TITLE "a,b 1,5 2,5"' and fixed[1] == "# 0,1 0,2 0,3"
    assert fixed[3] == "0.0 0.5 1.0"
    assert main(["check", str(target)]) == 0
    assert main(["fix", str(source), str(target)]) == 2
    assert main(["fix", str(source), str(target), "--force"]) == 0


ROWS = "0,1 0,5 0,9\n" * 8


def fix(folder, text, *extra, encoding="utf-8"):
    source, target = folder / "in.cube", folder / "out.cube"
    source.write_bytes(text.encode(encoding))
    return main(["fix", str(source), str(target), *extra]), target


def test_fix_never_overwrites_the_original(tmp_path, capsys):
    path = tmp_path / "a.cube"
    path.write_text("LUT_3D_SIZE 2\n" + ROWS)
    before = path.read_bytes()
    assert main(["fix", str(path), str(path), "--force"]) == 2
    assert "same file" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_fix_saves_nothing_when_there_is_nothing_to_fix(tmp_path, capsys):
    code, target = fix(tmp_path, "LUT_3D_SIZE 2\n" + ROWS.replace(",", "."))
    assert code == 0 and not target.exists()
    assert "nothing was saved" in capsys.readouterr().out


def test_fix_lists_faults_that_remain(tmp_path, capsys):
    code, target = fix(tmp_path, "LUT_3D_SIZE 3\n" + ROWS)
    assert code == 1 and target.exists()
    assert "should be 27 colour rows" in capsys.readouterr().out


@pytest.mark.parametrize("header", [
    "DOMAIN_MIN 0,0 0,0 0,0\nDOMAIN_MAX 1,5 1,5 1,5\n",
    "LUT_3D_INPUT_RANGE 0,0 1,5\n"])
def test_fix_includes_input_range_lines(tmp_path, header):
    code, target = fix(tmp_path, "LUT_3D_SIZE 2\n" + header + ROWS)
    assert code == 0
    assert load(target).input_range == ((0.0,) * 3, (1.5,) * 3)


def test_fix_rows_that_mix_in_whole_and_scientific_numbers(tmp_path):
    code, target = fix(tmp_path, "LUT_3D_SIZE 2\n" + "1,2e-05 0 1\n" * 8)
    assert code == 0
    assert load(target).table3d.rows[0] == (1.2e-05, 0.0, 1.0)


@pytest.mark.parametrize("encoding", ["utf-8", "cp1252", "utf-16"])
def test_fix_keeps_accented_titles(tmp_path, encoding):
    code, target = fix(
        tmp_path, 'TITLE "\u00c9t\u00e9 1,5"\nLUT_3D_SIZE 2\n' + ROWS, encoding=encoding)
    assert code == 0
    assert target.read_text(encoding="utf-8").startswith('TITLE "\u00c9t\u00e9 1,5"')


def test_fix_swap_red_blue(tmp_path, capsys):
    original = make_3d(17, look)
    source, target = tmp_path / "swapped.cube", tmp_path / "fixed.cube"
    save(Lut(table3d=Table3D(17, _swap_order(original.table3d.rows, 17))), source)
    before = source.read_text()
    assert main(["fix", str(source), str(target), "--swap-red-blue"]) == 0
    assert "WARNING" not in capsys.readouterr().out
    assert biggest_gap(load(target).table3d.rows, original.table3d.rows) < 1e-5
    assert source.read_text() == before
    assert main(["fix", str(source), str(target), "--swap-red-blue"]) == 2
    assert "--force" in capsys.readouterr().err
    assert main(["fix", str(source), str(target), "--swap-red-blue", "--force"]) == 0


def test_fix_swap_red_blue_warns_when_not_swapped_and_refuses_1d(tmp_path, capsys):
    good, target = tmp_path / "good.cube", tmp_path / "out.cube"
    save(make_3d(17, look), good)
    assert main(["fix", str(good), str(target), "--swap-red-blue"]) == 0
    assert "did not look swapped" in capsys.readouterr().out
    save(make_1d(), tmp_path / "curve.cube")
    assert main(["fix", str(tmp_path / "curve.cube"), str(tmp_path / "x.cube"),
                 "--swap-red-blue"]) == 2
    assert "1D" in capsys.readouterr().err
    assert not (tmp_path / "x.cube").exists()
