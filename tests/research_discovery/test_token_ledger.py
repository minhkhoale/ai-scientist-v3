import json
import pytest

from src.research_discovery.artifacts import Steps
from src.research_discovery.models import ValidationError
from src.research_discovery.token_ledger import TokenLedger, estimate_tokens, main
from src.ideation.role_runner import RoleAgent


def steps_for(tmp_path, role):
    ledger = TokenLedger(tmp_path)
    return Steps(tmp_path / 'steps', RoleAgent('codex'), role, ledger), ledger


def test_estimate_is_one_token_per_four_characters_rounded_up():
    assert estimate_tokens('') == 0 and estimate_tokens('abcd') == 1 and estimate_tokens('abcde') == 2


def test_each_real_call_is_counted_per_stage_with_prompt_and_result(tmp_path):
    steps, ledger = steps_for(tmp_path, lambda name, prompt, **kw: {'ok': 'x' * 40})
    steps.run('screen', 'screen', 'p' * 400, lambda raw: raw)
    steps.run('assess', 'assess_a', 'q' * 80, lambda raw: raw)
    stages = json.loads((tmp_path / 'token_usage.json').read_text())['stages']
    assert stages['screen']['prompt_tokens'] == 100 and stages['assess']['prompt_tokens'] == 20
    assert stages['screen']['output_tokens'] == estimate_tokens(json.dumps({'ok': 'x' * 40}))
    assert ledger.summary()['total']['calls'] == 2


def test_checkpoint_hit_is_reused_not_billed(tmp_path):
    steps, ledger = steps_for(tmp_path, lambda name, prompt, **kw: {'ok': 1})
    steps.run('screen', 'screen', 'p' * 400, lambda raw: raw)
    again, ledger2 = steps_for(tmp_path, lambda *a, **k: pytest.fail('model called'))
    again.run('screen', 'screen', 'p' * 400, lambda raw: raw)
    stage = ledger2.summary()['stages']['screen']
    assert stage['calls'] == 1 and stage['reused_steps'] == 1 and stage['prompt_tokens'] == 100


def test_failed_calls_still_count_because_they_consumed_quota(tmp_path):
    steps, ledger = steps_for(tmp_path, lambda name, prompt, **kw: None)
    with pytest.raises(ValidationError):
        steps.run('graph_extract', 'graph_extract_deep_00000', 'p' * 400, lambda raw: raw)
    steps.run_role_fn = lambda *a, **k: (_ for _ in ()).throw(RuntimeError('quota'))
    with pytest.raises(RuntimeError):
        steps.run('graph_extract', 'graph_extract_deep_00001', 'p' * 400, lambda raw: raw)
    stage = ledger.summary()['stages']['graph_extract']
    assert stage['calls'] == 2 and stage['failed_calls'] == 2 and stage['prompt_tokens'] == 200 and stage['output_tokens'] == 0


def test_totals_survive_a_restart_of_the_process(tmp_path):
    steps, _ = steps_for(tmp_path, lambda name, prompt, **kw: {'ok': 1})
    steps.run('screen', 'screen', 'p' * 400, lambda raw: raw)
    assert TokenLedger(tmp_path).summary()['total']['prompt_tokens'] == 100


def test_agent_reported_usage_is_kept_separately_from_the_estimate(tmp_path):
    def role(name, prompt, out_dir, **kw):
        (out_dir / 'agent.log').write_text('done\n{"usage":{"usageStatus":"reported","totalTokens":777}}\n')
        return {'ok': 1}
    steps, ledger = steps_for(tmp_path, role)
    steps.run('screen', 'screen', 'p' * 400, lambda raw: raw)
    total = ledger.summary()['total']
    assert total['reported_tokens'] == 777 and total['estimated_tokens'] != 777


def test_missing_usage_reports_zero(tmp_path):
    def role(name, prompt, out_dir, **kw):
        (out_dir / 'agent.log').write_text('{"usage":{"usageStatus":"missing","totalTokens":0}}\n')
        return {'ok': 1}
    steps, ledger = steps_for(tmp_path, role)
    steps.run('screen', 'screen', 'p', lambda raw: raw)
    assert ledger.summary()['total']['reported_tokens'] == 0


def test_cli_prints_running_totals_and_handles_an_empty_run(tmp_path, capsys):
    assert main([str(tmp_path)]) == 1
    steps, _ = steps_for(tmp_path, lambda name, prompt, **kw: {'ok': 1})
    steps.run('screen', 'screen', 'p' * 400, lambda raw: raw)
    assert main([str(tmp_path)]) == 0
    assert 'screen: 1 calls' in capsys.readouterr().out
