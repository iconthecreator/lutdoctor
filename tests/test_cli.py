"""The command itself: output, JSON and exit codes."""

import json

import pytest
from helpers import make_3d

from lutdoctor import save
from lutdoctor.cli import main


@pytest.fixture
def folder(tmp_path):
    save(make_3d(17), tmp_path / "good.cube")
    save(make_3d(8), tmp_path / "small.cube")
    (tmp_path / "broken.cube").write_text("LUT_3D_SIZE 2\n0 0 0\n")
    return tmp_path


@pytest.mark.parametrize("args, code", [
    (["good.cube"], 0), (["small.cube"], 0), (["small.cube", "--strict"], 1),
    (["broken.cube"], 1), (["good.cube", "broken.cube"], 1),
    (["missing.cube"], 2), (["photo.png"], 2)])
def test_check_exit_codes(folder, monkeypatch, args, code, capsys):
    monkeypatch.chdir(folder)
    assert main(["check", *args]) == code


def test_check_folder_as_json(folder, capsys):
    assert main(["check", str(folder), "--json"]) == 1
    results = json.loads(capsys.readouterr().out)
    assert [r["status"] for r in results] == ["broken", "ok", "warnings"]
    issue = results[0]["issues"][0]
    assert set(issue) == {"level", "code", "message", "line"}
    assert issue["code"] == "wrong-row-count"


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
