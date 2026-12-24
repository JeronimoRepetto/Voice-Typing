from voice_typing.core.single_instance import INSTANCE_NAMES, may_start
from voice_typing.platform.windows.single_instance import MUTEX_NAMES


def test_instance_names_are_the_new_and_the_legacy_project_names() -> None:
    assert INSTANCE_NAMES == ("voice-typing", "voice-typer")


def test_both_new_and_legacy_mutex_names_are_held() -> None:
    assert MUTEX_NAMES == (
        "Local\\voice-typing-single-instance",
        "Local\\voice-typer-single-instance",  # an old voice-typer build still running
    )


def test_starts_only_when_no_name_was_already_taken() -> None:
    assert may_start([False, False]) is True


def test_refuses_when_a_new_build_runs() -> None:
    assert may_start([True, False]) is False


def test_refuses_when_an_old_voice_typer_build_runs() -> None:
    assert may_start([False, True]) is False
    assert may_start([True, True]) is False
