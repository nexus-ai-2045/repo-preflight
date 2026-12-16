from pathlib import PurePosixPath


def test_macos_fixture_path():
    path = PurePosixPath("/Library/LaunchAgents/fixture.plist")
    assert path.suffix == ".plist"
