from pathlib import Path

import numpy as np
import soundfile as sf

from im4x_chain import cli, config, rx_plugins


NO_RX_STAGES = "[stages]\ndeplosive = false\ndeclick = false\ndenoise = false\n"


def test_process_checks_required_rx_before_any_file(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("IZOTOPE_RX_VST3_DIR", raising=False)
    monkeypatch.setattr(rx_plugins, "_system_vst3_dirs", lambda: (tmp_path / "no-vst3",))
    settings = tmp_path / "settings.toml"
    settings.write_text("[stages]\ndeplosive = false\ndenoise = false\n", encoding="utf-8")
    sources = [tmp_path / name for name in ("one.wav", "two.wav")]
    for path in sources:
        path.write_bytes(b"not read before RX verification")

    assert cli.main(["process", *map(str, sources), "--config", str(settings)]) == 1
    error = capsys.readouterr().err
    assert "RX 12 Mouth De-click.vst3" in error
    assert "not found" in error and "no-vst3" in error
    assert f'im4x-chain setup-rx --config "{settings}"' in error
    assert all(path.read_bytes() == b"not read before RX verification" for path in sources)


def test_reaper_check_validates_extra_once_and_writes_checked_config(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("IZOTOPE_RX_VST3_DIR", raising=False)
    monkeypatch.setattr(rx_plugins, "_system_vst3_dirs", lambda: (tmp_path,))
    plugin = tmp_path / "RX 12 De-ess.vst3"
    plugin.touch()
    settings = tmp_path / "settings.toml"
    snapshot = tmp_path / "batch.toml"
    settings.write_text(NO_RX_STAGES + '\n[process]\njobs = 3\n\n'
                        '[[plugins]]\nname = "De-ess"\nafter = "declick"\n', encoding="utf-8")
    checked = []

    def fake_state(path: Path, name: str, options):
        checked.append((path, name))
        raise RuntimeError("VST3 binary could not be loaded")

    monkeypatch.setattr(rx_plugins, "_plugin_state", fake_state)
    cmd = ["check-rx", "--config", str(settings), "--write-config", str(snapshot)]
    assert cli.main(cmd) == 1
    report = capsys.readouterr().out
    assert "De-ess" in report and "VST3 binary could not be loaded" in report
    assert "im4x-chain setup-rx" in report and not snapshot.exists()
    assert checked == [(plugin, "De-ess")]

    with settings.open("a", encoding="utf-8") as f:
        f.write("enabled = false\n")
    assert cli.main(cmd) == 0
    assert capsys.readouterr().out == "RX_OK 3\n"
    assert config.load(snapshot)[0] == config.load(settings)[0]
    assert checked == [(plugin, "De-ess")]


def test_process_without_rx_works_using_flag_overrides(tmp_path, monkeypatch):
    def unexpected_search(*args, **kwargs):
        raise AssertionError("RX should be skipped")

    monkeypatch.setattr(rx_plugins, "vst3_search_dirs", unexpected_search)
    settings = tmp_path / "settings.toml"
    settings.write_text('[[plugins]]\nname = "De-ess"\nafter = "start"\n', encoding="utf-8")
    source = tmp_path / "input.wav"
    sf.write(source, np.zeros(8000), 16000)
    out = tmp_path / "out"
    assert cli.main(["process", str(source), "--config", str(settings), "-o", str(out),
                     "--no-deplosive", "--no-declick", "--no-denoise", "--no-plugins",
                     "--no-eq", "--no-gate", "--no-leveler", "--no-comp", "--no-loudness"]) == 0
    assert sf.info(out / source.name).frames == 8000
