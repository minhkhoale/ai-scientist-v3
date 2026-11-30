import json

from src.experiment_jobs.controller import JobController, Policy
from src.experiment_jobs.slurm import Slurm
from src.living_report import report
from src.living_report.sink import ReportSink
from tests.experiment_jobs.test_controller import FakeCluster
from tests.living_report.test_living_report import proposal


def setup(tmp_path):
    rep = tmp_path / 'rep'
    report.init_report(rep, title='T', goal='g', proposals=[proposal(1), proposal(2)])
    cluster, sink = FakeCluster(), ReportSink(rep)
    ctl = JobController(tmp_path / 'jobs', slurm=Slurm(cluster), policy=Policy(max_running=4), on_submit=sink.on_submit,
                        on_event=sink.on_event, snapshot_fn=lambda r, c, d: d.mkdir(parents=True, exist_ok=True))
    return rep, cluster, ctl


def submit(ctl, tmp_path, **extra):
    spec = {'command': ['python', 'x.py'], 'experiment_id': 'X1', 'result_path': str(tmp_path / 'result.json'), **extra}
    return ctl.submit(spec, candidate='c', commit_id='abc', stage='full', repo='r')


def states(rep):
    return {e['id']: e['status'] for e in json.loads((rep / report.EXPERIMENTS).read_text())}


def test_submit_marks_running_and_a_judged_result_marks_done(tmp_path):
    rep, cluster, ctl = setup(tmp_path)
    submit(ctl, tmp_path)
    assert states(rep) == {'X1': 'RUNNING', 'X2': 'PENDING'}
    (tmp_path / 'result.json').write_text(json.dumps({'metrics': {'mse_reduction': 0.31}, 'verdict': 'supported'}))
    cluster.set('101', 'COMPLETED')
    ctl.poll()
    assert states(rep) == {'X1': 'DONE', 'X2': 'PENDING'} and report.verify(rep) == []
    evidence = json.loads((rep / report.EVIDENCE).read_text())[0]
    assert evidence['job_id'] == '101' and evidence['commit'] == 'abc' and evidence['metrics'] == {'mse_reduction': 0.31}


def test_result_without_a_verdict_leaves_the_experiment_running_for_the_agent(tmp_path):
    rep, cluster, ctl = setup(tmp_path)
    submit(ctl, tmp_path)
    (tmp_path / 'result.json').write_text(json.dumps({'metrics': {'m': 1}}))
    cluster.set('101', 'COMPLETED')
    (event,) = ctl.poll()
    assert event['needs_agent'] and states(rep)['X1'] == 'RUNNING'


def test_code_failure_is_recorded_as_failed_evidence(tmp_path):
    rep, cluster, ctl = setup(tmp_path)
    submit(ctl, tmp_path)
    cluster.set('101', 'OUT_OF_MEMORY', '1:0')
    ctl.poll()
    evidence = json.loads((rep / report.EVIDENCE).read_text())[0]
    assert states(rep)['X1'] == 'FAILED' and evidence['metrics']['failure_class'] == 'oom'


def test_automatic_retry_does_not_touch_the_report_until_the_chain_ends(tmp_path):
    rep, cluster, ctl = setup(tmp_path)
    submit(ctl, tmp_path)
    cluster.set('101', 'NODE_FAIL')
    (event,) = ctl.poll()
    assert event['kind'] == 'retried' and states(rep)['X1'] == 'RUNNING'
    assert json.loads((rep / report.EVIDENCE).read_text()) == []


def test_jobs_without_an_experiment_id_are_ignored(tmp_path):
    rep, cluster, ctl = setup(tmp_path)
    ctl.submit({'command': ['x']}, candidate='c', commit_id='a', stage='s', repo='r')
    cluster.set('101', 'FAILED', '1:0')
    ctl.poll()
    assert states(rep) == {'X1': 'PENDING', 'X2': 'PENDING'}
