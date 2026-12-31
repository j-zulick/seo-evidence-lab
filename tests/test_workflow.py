"""The workflow runs its steps in order, resumes a given run, and needs no orjson."""
import re
from pathlib import Path

import pytest

from seo_qa.workflow import build_workflow

ROOT = Path(__file__).resolve().parents[1]


class Recorder:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def create_run(self, requirement_id):
        self.calls.append(('create', requirement_id))
        return {'id': 'new-run'}

    def execute_run(self, run_id, inspector):
        self.calls.append(('execute', run_id, inspector))
        if self.fail:
            raise RuntimeError('inspection failed')

    def export_report(self, run_id):
        self.calls.append(('export', run_id))
        return {'run': run_id}


def test_new_run_is_created_executed_and_reported():
    store = Recorder()
    given = {'requirement_id': 'r1'}
    assert build_workflow(store, 'inspector').invoke(given) == {
        'requirement_id': 'r1', 'run_id': 'new-run', 'report': {'run': 'new-run'}}
    assert store.calls == [('create', 'r1'), ('execute', 'new-run', 'inspector'), ('export', 'new-run')]
    assert given == {'requirement_id': 'r1'}


def test_empty_run_id_creates_a_run():
    store = Recorder()
    assert build_workflow(store, 'inspector').invoke({'requirement_id': 'r1', 'run_id': None})['run_id'] == 'new-run'
    assert store.calls[0] == ('create', 'r1')


def test_given_run_is_resumed_not_created():
    store = Recorder()
    state = build_workflow(store, 'inspector').invoke({'requirement_id': 'r1', 'run_id': 'old-run'})
    assert state['run_id'] == 'old-run'
    assert store.calls == [('execute', 'old-run', 'inspector'), ('export', 'old-run')]


def test_failed_step_stops_the_run():
    store = Recorder(fail=True)
    with pytest.raises(RuntimeError, match='inspection failed'):
        build_workflow(store, 'inspector').invoke({'requirement_id': 'r1'})
    assert [call[0] for call in store.calls] == ['create', 'execute']


def test_locks_do_not_bring_back_orjson():
    for lock in ('requirements-demo.lock', 'requirements-runtime.lock'):
        names = {m.lower() for m in re.findall(r'^([A-Za-z0-9._-]+)==', (ROOT / lock).read_text(), re.M)}
        assert names and not names & {'orjson', 'langgraph', 'langgraph-sdk', 'langsmith'}
