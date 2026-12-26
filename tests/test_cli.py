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
