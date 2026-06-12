from subtitle_overlay import paths


def test_models_dir_is_under_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "project_root", lambda: tmp_path)
    result = paths.models_dir()

    assert result == tmp_path / "models"
    assert result.is_dir()
