"""Local TinyTeX trust is confined to the installation, in both validators."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.orchestrator import paper_step


@pytest.fixture(params=["orchestrator", "standalone"])
def validator(request):
    if request.param == "orchestrator":
        return paper_step
    script = Path(paper_step.__file__).parents[1] / "agents/skills/validate-paper/scripts/validate_compile_inputs.py"
    spec = importlib.util.spec_from_file_location("tinytex_validator_under_test", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_local_tinytex_home_aliases_and_recorder_containment(tmp_path, validator):
    account_home = tmp_path / "account"
    account_home.mkdir()
    alias_home = tmp_path / "home-alias"
    alias_home.symlink_to(account_home, target_is_directory=True)
    redirected_home = tmp_path / "codex-home"
    redirected_home.mkdir()
    tinytex = account_home / ".TinyTeX"
    tinytex.mkdir()
    cnf = tinytex / "texmf.cnf"
    cnf.write_text("% TeX configuration\n")
    secret = account_home / "secret.tex"
    secret.write_text("private\n")
    escape = tinytex / "escape.tex"
    escape.symlink_to(secret)
    sibling = account_home / ".TinyTeX-secret"
    sibling.mkdir()
    sibling_secret = sibling / "secret.tex"
    sibling_secret.write_text("private\n")
    paper = tmp_path / "paper"
    paper.mkdir()
    (paper / "paper.tex").write_text("manuscript\n")
    with (
        patch.object(Path, "home", return_value=redirected_home),
        patch("pwd.getpwuid", return_value=SimpleNamespace(pw_dir=str(alias_home))),
    ):
        roots = validator._local_tinytex_input_roots()
    assert alias_home / ".TinyTeX" in roots
    assert tinytex in roots
    assert redirected_home / ".TinyTeX" in roots
    with patch.object(validator, "LATEX_SYSTEM_INPUT_ROOTS", roots):
        for candidate in (cnf, alias_home / ".TinyTeX/texmf.cnf"):
            (paper / "paper.fls").write_text(f"PWD {paper}\nINPUT paper.tex\nINPUT {candidate}\n")
            validator.validate_latex_recorder_inputs(paper, fls_name="paper.fls")
        for candidate in (secret, sibling_secret, escape, tinytex / "../secret.tex"):
            (paper / "paper.fls").write_text(f"PWD {paper}\nINPUT {candidate}\n")
            with pytest.raises(RuntimeError, match="outside approved TeX roots"):
                validator.validate_latex_recorder_inputs(paper, fls_name="paper.fls")
