import pytest

from ditali.config import Config, ConfigError, DEFAULT_HOST, DEFAULT_MODEL, load_config


def test_defaults_when_file_missing(tmp_path):
    cfg = load_config(tmp_path / "nope.toml")
    assert cfg == Config(model=DEFAULT_MODEL, ollama_host=DEFAULT_HOST)


def test_reads_values_from_toml(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('model = "gemma3:27b"\nollama_host = "http://box:11434"\n')
    cfg = load_config(p)
    assert cfg.model == "gemma3:27b"
    assert cfg.ollama_host == "http://box:11434"


def test_partial_toml_keeps_defaults(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text('model = "llama3"\n')
    cfg = load_config(p)
    assert cfg.model == "llama3"
    assert cfg.ollama_host == DEFAULT_HOST


def test_malformed_toml_raises_config_error(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes(b"model = [")
    with pytest.raises(ConfigError, match=str(p)):
        load_config(p)
