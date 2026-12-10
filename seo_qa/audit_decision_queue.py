"""Audit decision queue: a priority grid over one imported crawl. Offline and deterministic.

Each finding names its severity, declared importance, source quality, effort, owner,
recrawl trigger and the crawled URLs that evidence it. A finding is SCHEDULED only when
every field is present and each evidence URL was observed in the crawl. Anything else is
HELD with the reasons and the smallest input that would unblock it. Held rows never enter
the schedule, whatever their severity.
"""
from __future__ import annotations

import hashlib
import json

CONTRACT = 'audit-decision-queue/v1'
GRID_SCHEMA = 'audit-priority-grid/v1'
SEVERITY = {'critical': 4, 'high': 3, 'medium': 2, 'low': 1}
IMPORTANCE = {'primary': 3, 'supporting': 2, 'archive': 1}
SOURCE_QUALITY = {'complete': 2, 'partial': 1}
EFFORT = {'xs': 1, 's': 2, 'm': 3, 'l': 5}
FIELDS = ('id', 'issue', 'severity', 'declared_importance', 'source_quality', 'effort', 'owner', 'recrawl_trigger')
UNBLOCK = {
    'missing_evidence': 'attach the crawled URLs that show the issue',
    'evidence_url_not_in_crawl': 'recrawl or correct the evidence URLs so each one appears in this crawl',
    'evidence_from_other_crawl': 'attach evidence from this crawl or rerun the queue on the matching crawl',
    'unknown_source_quality': 'state whether the crawl source is complete or partial',
}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def decide(observed, findings, source):
    """observed: {url: {'source_row': int, 'status': int|None}}; source: {'source_hash', ...}."""
    scheduled, held = [], []
    for finding in findings:
        reasons = []
        for field in FIELDS:
            if finding.get(field) in (None, '', {}):
                reasons.append('missing_' + field)
        scales = (('severity', SEVERITY), ('declared_importance', IMPORTANCE), ('effort', EFFORT))
        for field, scale in scales:
            if finding.get(field) is not None and finding[field] not in scale:
                reasons.append('unsupported_' + field)
        if finding.get('source_quality') is not None and finding['source_quality'] not in SOURCE_QUALITY:
            reasons.append('unknown_source_quality')
        evidence = finding.get('evidence') or {}
        urls = list(dict.fromkeys(evidence.get('urls') or []))
        if not urls:
            reasons.append('missing_evidence')
        if evidence.get('source_hash') not in (None, source['source_hash']):
            reasons.append('evidence_from_other_crawl')
        unseen = [url for url in urls if url not in observed]
        if unseen:
            reasons.append('evidence_url_not_in_crawl')
        row = {
            'id': finding.get('id'), 'issue': finding.get('issue'),
            'severity': finding.get('severity'), 'affected': len(urls) - len(unseen),
            'declared_importance': finding.get('declared_importance'),
            'source_quality': finding.get('source_quality'), 'effort': finding.get('effort'),
            'owner': finding.get('owner'), 'recrawl_trigger': finding.get('recrawl_trigger'),
        }
        if reasons:
            row.update(decision='HELD', reasons=reasons, unseen_urls=unseen,
                       unblock=[UNBLOCK.get(r, 'supply ' + r.split('_', 1)[1]) for r in reasons])
            held.append(row)
            continue
        row.update(decision='SCHEDULED', evidence=[
            {'url': url, 'source_row': observed[url]['source_row'], 'status': observed[url].get('status')}
            for url in urls])
        row['recrawl_trigger'] = dict(row['recrawl_trigger'], urls=urls)
        scheduled.append(row)
    scheduled.sort(key=lambda r: (-SEVERITY[r['severity']], -IMPORTANCE[r['declared_importance']],
                                  -SOURCE_QUALITY[r['source_quality']], -r['affected'],
                                  EFFORT[r['effort']], r['id']))
    for rank, row in enumerate(scheduled, 1):
        row['rank'] = rank
    smallest = min(scheduled, key=lambda r: (EFFORT[r['effort']], r['affected'], r['rank']), default=None)
    result = {
        'contract': CONTRACT, 'source': source,
        'scheduled': scheduled, 'held': held,
        'smallest_schedulable_change': smallest and {
            'id': smallest['id'], 'rank': smallest['rank'], 'effort': smallest['effort'],
            'owner': smallest['owner'], 'urls': [e['url'] for e in smallest['evidence']],
            'recrawl_trigger': smallest['recrawl_trigger']},
    }
    result['digest'] = _digest(result)
    return result


def build_queue(crawl, grid):
    """crawl: a crawl-observations/v1 import result; grid: an audit-priority-grid/v1 document."""
    if crawl.get('contract') != 'crawl-observations/v1' or not crawl.get('valid'):
        raise ValueError('A valid crawl-observations/v1 import is required')
    if not isinstance(grid, dict) or grid.get('schema') != GRID_SCHEMA or not isinstance(grid.get('findings'), list):
        raise ValueError('Grid requires schema ' + GRID_SCHEMA + ' and a findings list')
    observed = {row['url']: {'source_row': row['source_row'], 'status': row.get('status')} for row in crawl['rows']}
    meta = crawl['metadata']
    source = {'contract': crawl['contract'], 'source_hash': crawl['source_hash'],
              'source_ref': meta.get('source_ref'), 'captured_at': meta.get('captured_at')}
    return decide(observed, grid['findings'], source)


def main(argv=None):
    import argparse
    from pathlib import Path
    from .crawl_uploads import import_upload
    parser = argparse.ArgumentParser(description='Schedule or hold audit findings against one saved crawl.')
    parser.add_argument('crawl', help='crawl-upload/v1 JSON file')
    parser.add_argument('grid', help='audit-priority-grid/v1 JSON file')
    args = parser.parse_args(argv)
    crawl = import_upload(Path(args.crawl).read_bytes(), 'json')
    grid = json.loads(Path(args.grid).read_text(encoding='utf-8'))
    print(json.dumps(build_queue(crawl, grid), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
