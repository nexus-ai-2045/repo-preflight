from pathlib import PureWindowsPath


def test_windows_fixture_path():
    assert PureWindowsPath("C:/fixture/check.ps1").suffix == ".ps1"
