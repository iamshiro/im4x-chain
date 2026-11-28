import sys
import time

import pytest

from im4x_chain import config, rx_plugins as rx


@pytest.mark.parametrize("old_rx", [
    "",
    "[rx] # paths\nvst3_dirs = [\n  'old folder',\n] # keep this comment\n\n",
    "rx = { vst3_dirs = ['old folder'] }\n\n",
    "rx.vst3_dirs = ['old folder']\n\n",
])
def test_save_changes_only_rx_dirs(tmp_path, old_rx):
    cfg = tmp_path / "config.toml"
    other_settings = (
        "# User settings\n"
        "[process]\n"
        "jobs = 1 # keep serial\n\n"
        "[[plugins]]\n"
        "name = 'De-ess'\n"
        "after = 'start'\n"
        "[plugins.settings]\n"
        "'My parameter' = -16 # retain this comment\n"
    )
    cfg.write_bytes((old_rx + other_settings).encode("utf-8"))
    old, _ = config.load(cfg)

    dirs = [str(tmp_path / "Плагины RX"), str(tmp_path / "More VST3")]
    config.save_rx_vst3_dirs(cfg, dirs)
    new, _ = config.load(cfg)
    assert new == (old | {"rx": {"vst3_dirs": dirs}})
    saved = cfg.read_bytes().decode("utf-8")
    assert other_settings in saved
    if "keep this comment" in old_rx:
        assert "# keep this comment" in saved
    config.save_rx_vst3_dirs(cfg, dirs)
    assert cfg.read_bytes().decode("utf-8") == saved


def test_save_creates_a_config_with_only_rx_settings(tmp_path):
    cfg = tmp_path / "im4x-chain" / "config.toml"
    assert not cfg.exists()
    config.save_rx_vst3_dirs(cfg, [])
    assert config.load(cfg)[0] == {"rx": {"vst3_dirs": []}}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows setup window")
def test_window_selects_two_folders_saves_and_reopens(tmp_path, monkeypatch):
    import tkinter as tk
    from im4x_chain import rx_setup

    monkeypatch.delenv("IZOTOPE_RX_VST3_DIR", raising=False)
    monkeypatch.setenv("CommonProgramFiles", str(tmp_path / "Standard"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Home"))
    paths = [tmp_path / "Плагины RX", tmp_path / "Second VST3"]
    first = paths[0] / "iZotope" / rx.DECLICK_PLUGIN
    first.mkdir(parents=True)
    paths[1].mkdir()
    second = paths[1] / rx.DEPLOSIVE_PLUGIN
    second.touch()
    picks = iter(str(f) for f in paths)
    monkeypatch.setattr(rx_setup.filedialog, "askdirectory", lambda **_kw: next(picks))

    cfg = tmp_path / "config.toml"
    orig = b"[denoise]\nreduction_db = 15\n"
    cfg.write_bytes(orig)

    def open_window(dirs):
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            pytest.skip(f"Tk display unavailable: {exc}")
        root.withdraw()
        return rx_setup.RxSetupWindow(root, cfg, dirs)

    def wait_for_scan(window):
        deadline = time.monotonic() + 10
        window.root.update()
        while window.process is not None and time.monotonic() < deadline:
            time.sleep(0.02)
            window.root.update()
        assert window.process is None, "RX scan did not finish"

    window = open_window([])
    try:
        wait_for_scan(window)
        for folder in paths:
            window.add_button.invoke()
            wait_for_scan(window)
            assert str(folder) in window.folders.get(0, tk.END)
        assert window.rows["RX 12 Mouth De-click"][0].get() == str(first)
        assert window.rows["RX 12 De-plosive"][0].get() == str(second)
        window.probe_button.invoke()
        wait_for_scan(window)
        assert window.rows["RX 12 De-plosive"][1].get() == "Ошибка загрузки"
        assert cfg.read_bytes() == orig
        window.save_button.invoke()
    finally:
        window.close()

    stored, _ = config.load(cfg)
    assert stored == {"denoise": {"reduction_db": 15.0}, "rx": {"vst3_dirs": list(map(str, paths))}}
    saved = cfg.read_bytes()
    reopened = open_window(stored["rx"]["vst3_dirs"])
    try:
        wait_for_scan(reopened)
        assert reopened.folders.get(0, tk.END) == tuple(map(str, paths))
        reopened.folders.selection_set(0)
        reopened.remove_folders()
        wait_for_scan(reopened)
        assert reopened.rows["RX 12 Mouth De-click"][0].get() != str(first)
    finally:
        reopened.close()
    assert cfg.read_bytes() == saved
