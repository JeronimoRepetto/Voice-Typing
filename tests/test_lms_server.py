from voice_typing.adapters.lms_server import ensure_server, models_url


def test_models_url_from_base_url() -> None:
    assert models_url("http://127.0.0.1:1234/v1/") == "http://127.0.0.1:1234/v1/models"


def test_reachable_server_is_left_alone() -> None:
    started: list[bool] = []
    outcome = ensure_server(probe=lambda: True, start=lambda: started.append(True) or True)
    assert outcome == "running"
    assert started == []


def test_unreachable_server_is_started_once() -> None:
    probes = iter([False, True])
    started: list[bool] = []
    outcome = ensure_server(probe=lambda: next(probes), start=lambda: started.append(True) or True)
    assert outcome == "started"
    assert started == [True]


def test_start_failure_is_reported_not_raised() -> None:
    outcome = ensure_server(probe=lambda: False, start=lambda: False)
    assert outcome == "start-failed"


def test_start_that_does_not_bring_server_up() -> None:
    outcome = ensure_server(probe=lambda: False, start=lambda: True)
    assert outcome == "still-unreachable"


def test_start_exception_is_reported() -> None:
    def boom() -> bool:
        raise FileNotFoundError("lms")

    assert ensure_server(probe=lambda: False, start=boom).startswith("start-failed")


from voice_typing.adapters.lms_server import loaded_instances  # noqa: E402


def test_loaded_instances_picks_only_the_configured_model() -> None:
    ps = [
        {"identifier": "qwen/qwen3-4b-2507", "modelKey": "qwen/qwen3-4b-2507"},
        {"identifier": "qwen/qwen3-4b-2507:2", "modelKey": "qwen/qwen3-4b-2507"},
        {"identifier": "owner-chat", "modelKey": "google/gemma-3-12b"},
        {"identifier": "qwen/qwen3-4b-2507-other", "modelKey": "qwen/qwen3-4b-2507-other"},
    ]
    assert loaded_instances(ps, "qwen/qwen3-4b-2507") == [
        "qwen/qwen3-4b-2507",
        "qwen/qwen3-4b-2507:2",
    ]


def test_loaded_instances_ignores_quant_suffix_and_case() -> None:
    ps = [{"identifier": "Qwen/Qwen3-4B-2507", "modelKey": "qwen/qwen3-4b-2507"}]
    assert loaded_instances(ps, "qwen/qwen3-4b-2507@q6_k") == ["Qwen/Qwen3-4B-2507"]


def test_loaded_instances_tolerates_garbage() -> None:
    assert loaded_instances(None, "m") == []
    assert loaded_instances({"identifier": "m"}, "m") == []
    assert loaded_instances([1, "m", {"modelKey": 3}], "m") == []
    assert loaded_instances([], "") == []


def test_find_lms_default_install_per_os(tmp_path) -> None:
    from voice_typing.adapters.lms_server import find_lms

    bin_dir = tmp_path / ".lmstudio" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "lms").write_text("")
    (bin_dir / "lms.exe").write_text("")
    assert find_lms(home=tmp_path, which=lambda _: None, os_name="posix") == str(bin_dir / "lms")
    assert find_lms(home=tmp_path, which=lambda _: None, os_name="nt") == str(bin_dir / "lms.exe")
    assert find_lms(home=tmp_path, which=lambda _: "/usr/bin/lms", os_name="posix") == "/usr/bin/lms"
