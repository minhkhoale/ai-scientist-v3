import json
import pytest

from src.living_report import cli, report
from src.living_report.blocks import block_ids, read_block, replace_block


def proposal(idx, threshold='at least 25% lower MSE'):
    return {'id': f'cand_{idx}', 'elo': 1200.0, 'bundle': {
        'title': f'Idea {idx}', 'statement': f'Claim {idx}', 'mechanism': f'Mechanism {idx}', 'gap_id': 'G1',
        'falsifier': {'description': 'gradients disagree', 'measurement': 'held-out MSE'},
        'first_experiment': {'scale': 'CPU, K=8', 'success_criterion': threshold, 'compute_estimate_gpu_hours': 0},
        'risks': ['tails']}}


@pytest.fixture
def out(tmp_path):
    report.init_report(tmp_path, title='T', goal='Solve X', proposals=[proposal(1), proposal(2)], gaps=[{'id': 'G1', 'statement': 'gap one'}])
    return tmp_path


def text(out):
    return (out / report.REPORT).read_text()


def test_blocks_replace_one_block_and_reject_unknown():
    doc = '# t\n<!-- block:a -->\nold\n<!-- /block:a -->\nkeep\n'
    assert replace_block(doc, 'a', 'new') == '# t\n<!-- block:a -->\nnew\n<!-- /block:a -->\nkeep\n'
    assert read_block(doc, 'a') == 'old' and block_ids(doc) == ['a']
    with pytest.raises(KeyError):
        replace_block(doc, 'b', 'x')


def test_init_marks_every_experiment_pending_and_freezes_preregistration(out):
    body = text(out)
    assert body.count('**PENDING**') >= 4 and 'SHA-256' in body and 'Mechanism 1' in body and 'gap one' in body
    prereg = json.loads((out / report.PREREG).read_text())
    assert [e['id'] for e in prereg['frozen']] == ['X1', 'X2'] and report.verify(out) == []


def test_init_refuses_to_overwrite(out):
    with pytest.raises(FileExistsError):
        report.init_report(out, title='T', goal='g', proposals=[proposal(1)])


def test_result_flips_one_row_adds_evidence_and_leaves_the_rest_pending(out):
    eid = report.record_result(out, 'X1', 'DONE', metrics={'mse_reduction': 0.31}, verdict='supported', job_id='123',
                               commit='abc', files=['r/x.json'], narrative='The reduction was 0.31 against the 25% rule.')
    body = text(out)
    assert eid == 'E1' and 'DONE (supported)' in body and '[E1]' in body and 'job 123' in body
    assert '**PENDING**: **PENDING**' not in body and 'X2' in body
    assert '1 of 2 required experiments are done' in body and 'Still **PENDING**: X2' in body
    assert '**PENDING**' in read_block(body, 'result-X2') and report.verify(out) == []


def test_narrative_with_a_number_not_in_the_evidence_is_rejected_and_nothing_changes(out):
    before = text(out)
    with pytest.raises(ValueError, match='absent from the evidence'):
        report.record_result(out, 'X1', 'DONE', metrics={'mse_reduction': 0.31}, verdict='supported',
                             narrative='It improved 0.45.')
    assert text(out) == before and json.loads((out / report.EVIDENCE).read_text()) == []


def test_done_needs_metrics_and_a_verdict(out):
    with pytest.raises(ValueError):
        report.record_result(out, 'X1', 'DONE', metrics={}, verdict='supported')
    with pytest.raises(ValueError):
        report.record_result(out, 'X1', 'DONE', metrics={'a': 1}, verdict='great')


def test_failed_run_is_recorded_without_a_verdict(out):
    report.record_result(out, 'X2', 'FAILED', job_id='9', metrics={'exit_code': 137})
    assert 'FAILED' in text(out) and report.verify(out) == []


def test_amendment_is_numbered_flagged_after_results_and_keeps_verify_clean(out):
    first = report.amend(out, 'X1', 'threshold', 'at least 20% lower MSE', 'interim data showed the rule was too strict')
    report.record_result(out, 'X1', 'DONE', metrics={'m': 1}, verdict='inconclusive')
    second = report.amend(out, 'X1', 'metric', 'test MSE', 'wrong split named')
    amendments = json.loads((out / report.AMENDMENTS).read_text())
    assert (first, second) == ('A1', 'A2') and [a['after_results'] for a in amendments] == [False, True]
    assert 'at least 20% lower MSE' in text(out) and report.verify(out) == []


def test_silent_edit_of_a_frozen_field_is_detected(out):
    data = json.loads((out / report.EXPERIMENTS).read_text())
    data[0]['threshold'] = 'quietly easier'
    (out / report.EXPERIMENTS).write_text(json.dumps(data))
    assert any('X1.threshold' in p for p in report.verify(out))


def test_amend_rejects_unfrozen_fields_and_missing_reason(out):
    with pytest.raises(ValueError):
        report.amend(out, 'X1', 'status', 'DONE', 'cheat')
    with pytest.raises(ValueError):
        report.amend(out, 'X1', 'threshold', 'x', '  ')


def test_running_status_updates_table_and_progress(out):
    report.set_status(out, 'X1', 'RUNNING')
    assert '1 running' in text(out) and 'RUNNING' in text(out)
    with pytest.raises(ValueError):
        report.set_status(out, 'X1', 'DONE')


def test_cli_end_to_end(tmp_path, capsys):
    run = tmp_path / 'run'
    run.mkdir()
    (run / 'proposals.jsonl').write_text(''.join(json.dumps(proposal(i)) + '\n' for i in (1, 2, 3)))
    (run / 'gaps.json').write_text(json.dumps({'gaps': [{'id': 'G1', 'statement': 's'}]}))
    (run / 'goal.md').write_text('the goal')
    (run / 'selected.jsonl').write_text(json.dumps(proposal(2)) + '\n')
    out = tmp_path / 'rep'
    assert cli.main(['init', str(run), '--out', str(out), '--title', 'My report']) == 0
    assert json.loads((out / report.EXPERIMENTS).read_text())[0]['proposal_id'] == 'cand_2'
    (tmp_path / 'm.json').write_text('{"x": 2}')
    assert cli.main(['result', str(out), 'X1', 'DONE', '--metrics', str(tmp_path / 'm.json'), '--verdict', 'refuted']) == 0
    assert cli.main(['verify', str(out)]) == 0
    capsys.readouterr()
    assert cli.main(['status', str(out)]) == 0 and 'DONE\trefuted' in capsys.readouterr().out
    assert cli.main(['result', str(out), 'X9', 'FAILED']) == 2
    assert cli.main(['init', str(run), '--out', str(tmp_path / 'r2'), '--title', 't', '--ids', 'nope']) == 2
