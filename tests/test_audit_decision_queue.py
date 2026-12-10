import copy
import json
from pathlib import Path

import pytest

from seo_qa.audit_decision_queue import build_queue, main
from seo_qa.crawl_uploads import import_upload

BASE = Path(__file__).resolve().parents[1]
CRAWL = BASE / 'fixtures/audit-queue/garden-crawl.json'
GRID = BASE / 'fixtures/audit-queue/garden-grid.json'


def crawl():
    return import_upload(CRAWL.read_bytes(), 'json')


def grid():
    return json.loads(GRID.read_text())


def finding(document, ident):
    return next(f for f in document['findings'] if f['id'] == ident)


def test_critical_finding_without_evidence_is_held_and_eligible_rows_are_scheduled():
    queue = build_queue(crawl(), grid())
    assert [(r['id'], r['decision']) for r in queue['held']] == [('canonical-compost', 'HELD')]
    assert queue['held'][0]['severity'] == 'critical'
    assert queue['held'][0]['reasons'] == ['missing_evidence']
    assert [(r['rank'], r['id'], r['affected']) for r in queue['scheduled']] == [
        (1, 'redirect-loop-tools', 2), (2, 'missing-title-seeds', 2)]
    assert 'canonical-compost' not in {r['id'] for r in queue['scheduled']}


def test_smallest_schedulable_change_is_lowest_effort_scheduled_row():
    change = build_queue(crawl(), grid())['smallest_schedulable_change']
    assert change['id'] == 'missing-title-seeds'
    assert (change['effort'], change['owner'], change['rank']) == ('xs', 'content', 2)
    assert change['recrawl_trigger']['urls'] == change['urls'] == [
        'https://garden.test/seeds/tomato', 'https://garden.test/seeds/bean']


def test_scheduled_rows_reference_exact_crawl_rows():
    queue = build_queue(crawl(), grid())
    loop = queue['scheduled'][0]
    assert [(e['source_row'], e['status']) for e in loop['evidence']] == [(4, 301), (5, 301)]
    assert queue['source']['source_hash'] == crawl()['source_hash']


def test_attaching_crawled_evidence_schedules_the_critical_finding_first():
    document = grid()
    finding(document, 'canonical-compost')['evidence'] = {'urls': ['https://garden.test/guides/compost']}
    queue = build_queue(crawl(), document)
    assert queue['held'] == []
    assert queue['scheduled'][0]['id'] == 'canonical-compost'


@pytest.mark.parametrize('change, reason', [
    ({'evidence': {'urls': ['https://garden.test/guides/compost-2025']}}, 'evidence_url_not_in_crawl'),
    ({'evidence': {'urls': ['https://garden.test/guides/compost'], 'source_hash': '0' * 64}}, 'evidence_from_other_crawl'),
    ({'evidence': {'urls': ['https://garden.test/guides/compost']}, 'source_quality': 'unknown'}, 'unknown_source_quality'),
    ({'evidence': {'urls': ['https://garden.test/guides/compost']}, 'owner': ''}, 'missing_owner'),
    ({'evidence': {'urls': ['https://garden.test/guides/compost']}, 'recrawl_trigger': None}, 'missing_recrawl_trigger'),
])
def test_other_gaps_also_hold(change, reason):
    document = grid()
    finding(document, 'canonical-compost').update(change)
    held = build_queue(crawl(), document)['held']
    assert [r['id'] for r in held] == ['canonical-compost']
    assert reason in held[0]['reasons'] and held[0]['unblock']


def test_replay_is_deterministic_and_matches_saved_example(capsys):
    first, second = build_queue(crawl(), grid()), build_queue(crawl(), copy.deepcopy(grid()))
    assert first == second
    main([str(CRAWL), str(GRID)])
    printed = json.loads(capsys.readouterr().out)
    assert printed == json.loads((BASE / 'examples/audit-decision-queue.json').read_text()) == first


def test_rejects_invalid_inputs():
    with pytest.raises(ValueError):
        build_queue({'contract': 'other'}, grid())
    with pytest.raises(ValueError):
        build_queue(crawl(), {'findings': []})
