from pathlib import Path

from voice_typing.core.paths import AppPaths
from voice_typing.user_files import packaged_example, prepare_user_files


def _paths(root: Path) -> AppPaths:
    return AppPaths(
        config=root / "cfg" / "config.toml",
        state=root / "data" / "state.json",
        voiceprint=root / "data" / "voiceprint.npz",
        log=root / "data" / "voice-typing.log",
    )


def _repo(root: Path) -> Path:
    repo = root / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text("[project]\n", encoding="utf-8")
    return repo


def test_legacy_files_are_copied_and_originals_kept(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "config.toml").write_text('language = "es"\n', encoding="utf-8")
    (repo / "state.json").write_text('{"llm_enabled": true}', encoding="utf-8")
    (repo / "voiceprint.npz").write_bytes(b"\x00npz")
    paths = _paths(tmp_path)

    actions = prepare_user_files(paths, repo, repo / "config.example.toml")

    assert paths.config.read_text(encoding="utf-8") == 'language = "es"\n'
    assert paths.state.read_text(encoding="utf-8") == '{"llm_enabled": true}'
    assert paths.voiceprint.read_bytes() == b"\x00npz"
    assert (repo / "config.toml").exists() and (repo / "state.json").exists()
    assert len(actions) == 3 and all("copied" in a for a in actions)


def test_second_start_does_nothing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "config.toml").write_text("a = 1\n", encoding="utf-8")
    paths = _paths(tmp_path)
    prepare_user_files(paths, repo, None)
    paths.config.write_text("edited = true\n", encoding="utf-8")
    (repo / "config.toml").write_text("changed = 1\n", encoding="utf-8")

    assert prepare_user_files(paths, repo, None) == []
    assert paths.config.read_text(encoding="utf-8") == "edited = true\n"


def test_first_run_writes_the_example(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    example = repo / "config.example.toml"
    example.write_text("# example\n", encoding="utf-8")
    paths = _paths(tmp_path)

    actions = prepare_user_files(paths, repo, example)

    assert paths.config.read_text(encoding="utf-8") == "# example\n"
    assert actions == [f"wrote {paths.config} from {example}"]


def test_missing_example_leaves_defaults(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    assert prepare_user_files(paths, None, tmp_path / "nope.toml") == []
    assert not paths.config.exists()


def test_old_user_dirs_are_copied_before_repo_files(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "config.toml").write_text("source = 'repo'\n", encoding="utf-8")
    old = AppPaths(
        config=tmp_path / "old" / "cfg" / "config.toml",
        state=tmp_path / "old" / "data" / "state.json",
        voiceprint=tmp_path / "old" / "data" / "voiceprint.npz",
        log=tmp_path / "old" / "data" / "voice-typer.log",
    )
    old.config.parent.mkdir(parents=True)
    old.state.parent.mkdir(parents=True)
    old.config.write_text("source = 'old user dir'\n", encoding="utf-8")
    old.state.write_text("{}", encoding="utf-8")
    paths = _paths(tmp_path)

    actions = prepare_user_files(paths, repo, None, legacy_user=old)

    assert paths.config.read_text(encoding="utf-8") == "source = 'old user dir'\n"
    assert paths.state.read_text(encoding="utf-8") == "{}"
    assert old.config.exists() and old.state.exists()  # originals kept
    assert actions == [f"copied {old.config} -> {paths.config}", f"copied {old.state} -> {paths.state}"]


def test_first_run_copies_the_packaged_example(tmp_path: Path) -> None:
    paths = _paths(tmp_path)

    actions = prepare_user_files(paths, None, packaged_example())

    assert paths.config.read_bytes() == packaged_example().read_bytes()
    assert len(actions) == 1 and actions[0].startswith(f"wrote {paths.config} from ")


def test_packaged_example_lives_inside_the_package() -> None:
    import voice_typing

    example = Path(str(packaged_example()))
    assert example.name == "config.example.toml"
    assert Path(voice_typing.__file__).resolve().parent in example.resolve().parents
