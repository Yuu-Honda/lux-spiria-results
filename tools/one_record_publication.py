"""Publish the independently audited November 30 evidence-budget study."""

from argparse import ArgumentParser
from hashlib import sha256
from html import escape
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[1]
_spec = spec_from_file_location('prior_publication', ROOT / 'tools/no_diagnostic_publication.py')
prior_publication = module_from_spec(_spec)
_spec.loader.exec_module(prior_publication)

apply_updates = prior_publication.apply_updates
choose = prior_publication.choose
detail = prior_publication.detail
digest = prior_publication.digest
exact_fields = prior_publication.exact_fields
require = prior_publication.require
section = prior_publication.section
table = prior_publication.table
valid_text = prior_publication.valid_text
BASE = prior_publication.BASE
PRIOR = prior_publication.PRIOR
DATE = '2026-11-30'
STUDY = f'studies/{DATE}-one-record/'
DATA = f'data/one-record-{DATE}.json'
SHIORI_DATA = f'data/shiori-resonance-{DATE}.json'
SHIORI_APPROVED_SHA256 = '427b46f58a7385b614e4bb71df9a6eaff3981a93f615e435b9c635fd0ac6ad81'
MECHANISMS = {'W01': 'A', 'W02': 'A', 'W03': 'A', 'W04': 'B', 'W05': 'B', 'W06': 'B'}
ARMS = ('one_original', 'one_plus_judgment', 'all_originals')
SCHEMA = 'lux-spiria-one-record.v1'
MARKER = '<aside class="finding-callout" id="one-record-followup"'
PANEL = prior_publication.ONE_RECORD_PANEL
README_START = '<!-- ONE_RECORD_STUDY_START -->'
README_END = '<!-- ONE_RECORD_STUDY_END -->'


def validate(data, prior_bytes):
    exact_fields(data, 'schema date protocol_sha256 prior_public_sha256 independent_histories contexts cases rows audit boundaries', 'export')
    require(data['schema'] == SCHEMA and data['date'] == DATE, 'Unexpected study schema or date')
    require(type(data['independent_histories']) is int and data['independent_histories'] == 6, 'Expected six matched histories')
    require(type(data['contexts']) is int and data['contexts'] == 18, 'Expected eighteen fresh contexts')
    require(digest(data['protocol_sha256']), 'Invalid protocol digest')
    require(data['prior_public_sha256'] == sha256(prior_bytes).hexdigest(), 'Prior public export digest differs')
    exact_fields(data['audit'], 'status sha256', 'audit')
    require(data['audit']['status'] == 'approved' and digest(data['audit']['sha256']), 'Independent audit is required')
    require(type(data['boundaries']) is list and data['boundaries'] and all(map(valid_text, data['boundaries'])), 'Expected limits')

    prior = json.loads(prior_bytes)
    old_worlds = {world['world_id']: world for world in prior['worlds']}
    old_tasks = {
        row['world_id']: row['task'] for row in prior['rows']
        if row['phase'] == 'same_version' and row['arm'] == 'raw_plus_judgment'
    }
    cases = {}
    require(type(data['cases']) is list and len(data['cases']) == 6, 'Expected six cases')
    for case in data['cases']:
        exact_fields(case, 'world_id mechanism contract_text input acceptable_operations selected_source_id selected_case_id selected_round', 'case')
        world = case['world_id']
        require(world in MECHANISMS and world not in cases and case['mechanism'] == MECHANISMS[world], 'Invalid case history')
        require(valid_text(case['contract_text']) and type(case['input']) is dict, 'Invalid contract or input')
        old = old_tasks[world]
        originals = {item['source_id']: item for item in old['original_sources']}
        require(len(originals) == 6 and old['initial_judgment']['native_status'] == 'retained', 'Invalid archived history')
        chosen = originals.get(case['selected_source_id'])
        require(chosen is not None and chosen['case_id'] == case['selected_case_id'] and chosen['round'] == case['selected_round'], 'Selected source metadata differs')
        acceptable = case['acceptable_operations']
        require(type(acceptable) is list and len(acceptable) == 1 and acceptable[0] in old_worlds[world]['operations'], 'Expected one precomputed acceptable operation')
        cases[world] = case

    seen_cells, seen_ids = set(), set()
    require(type(data['rows']) is list and len(data['rows']) == 18, 'Expected eighteen choice records')
    for row in data['rows']:
        exact_fields(row, 'id world_id mechanism phase arm final accepted state_valid process_completed status task_sha256 final_sha256 artifact_sha256', 'choice')
        world, arm, identity = row['world_id'], row['arm'], row['id']
        cell = world, arm
        require(world in cases and row['mechanism'] == MECHANISMS[world] and row['phase'] == 'same_version' and arm in ARMS and cell not in seen_cells, 'Invalid or duplicate study cell')
        require(isinstance(identity, str) and re.fullmatch(r'[\w-]{1,64}', identity, re.ASCII) and identity not in seen_ids, 'Invalid or duplicate choice ID')
        seen_cells.add(cell)
        seen_ids.add(identity)
        require(digest(row['task_sha256']) and digest(row['final_sha256']), 'Invalid choice digest')

        final = row['final']
        exact_fields(final, 'decision operation reason historical_source_ids current_mapping', 'final choice')
        execute = final['decision'] == 'execute'
        require(execute or final['decision'] == 'abstain', 'Unknown decision')
        require(final['operation'] in old_worlds[world]['operations'] if execute else final['operation'] is None, 'Invalid operation')
        require(valid_text(final['reason']) and final['current_mapping'] in ('known', 'uncertain'), 'Missing reason or evidence self-assessment')
        old = old_tasks[world]
        offered = {cases[world]['selected_source_id']}
        if arm == 'all_originals':
            offered = {entry['source_id'] for entry in old['original_sources']}
        if arm == 'one_plus_judgment':
            offered.add(old['initial_judgment']['source_id'])
        ids = final['historical_source_ids']
        require(type(ids) is list and len(ids) <= 3 and all(isinstance(item, str) for item in ids)
                and len(set(ids)) == len(ids) and set(ids) <= offered, 'Choice cites too many or unavailable sources')

        require(type(row['accepted']) is bool and all(row[key] is None or type(row[key]) is bool for key in ('process_completed', 'state_valid')), 'Invalid validation fields')
        require(row['artifact_sha256'] is None or digest(row['artifact_sha256']), 'Invalid artifact digest')
        if execute:
            require(row['status'] in ('success', 'sql_error_rolled_back', 'worker_error', None), 'Unknown worker status')
        else:
            require(all(row[key] is None for key in ('state_valid', 'process_completed', 'status', 'artifact_sha256')), 'Abstention includes an execution result')
        accepted = execute and row['process_completed'] is True and row['state_valid'] is True
        require(row['accepted'] == accepted, 'Outcome does not match validation')
        if accepted:
            require(digest(row['artifact_sha256']) and final['operation'] in cases[world]['acceptable_operations'], 'Accepted artifact or operation differs')
    return data


def read_export(root, source=None):
    path = Path(source) if source is not None else root / DATA
    if source is None and not path.exists() and not path.is_symlink():
        return None
    require(path.is_file() and not path.is_symlink(), 'Export must be a regular file')
    raw = path.read_bytes()
    data = json.loads(raw.decode(), object_pairs_hook=prior_publication.unique_object, parse_constant=prior_publication.reject_constant)
    return validate(data, (root / PRIOR).read_bytes()), raw


def installed_data(root=ROOT):
    loaded = read_export(root)
    return loaded[0] if loaded else None


def title(lang):
    return choose(lang, '原記録が1件のとき、保存した判断は役立つか', 'Does saved judgment help when only one original record is available?')


def labels(lang):
    return (choose(lang, '原記録1件', 'One original'), choose(lang, '同じ1件と保存判断', 'Same original + judgment'), choose(lang, '原記録6件', 'Six originals'))


def finding(data, lang):
    first, with_judgment, all_originals = [sum(row['accepted'] for row in data['rows'] if row['arm'] == arm) for arm in ARMS]
    difference = with_judgment - first
    return choose(lang,
        f'受理は原記録1件で{first}/6、同じ1件に保存判断を加えると{with_judgment}/6、原記録6件では{all_originals}/6でした。1件の両条件を比べた差は{difference:+d}件です。',
        f'Acceptance was {first}/6 with one original, {with_judgment}/6 with the same original and the saved judgment, and {all_originals}/6 with six originals. The paired one-record conditions differed by {difference:+d} accepted artifacts.')


def interpretation(data, lang):
    indexed = {(row['world_id'], row['arm']): row for row in data['rows']}
    gains = []
    for world in MECHANISMS:
        original = indexed[world, 'one_original']
        judgment = indexed[world, 'one_plus_judgment']
        if original['final']['decision'] == 'abstain' and judgment['accepted']:
            gains.append(world)
    executed = [row for row in data['rows'] if row['final']['decision'] == 'execute']
    text = choose(lang,
        f'実行を選んだ{len(executed)}件のうち、成果物が受理されたのは{sum(row["accepted"] for row in executed)}件です。',
        f'Of the {len(executed)} choices to execute, {sum(row["accepted"] for row in executed)} produced accepted artifacts.')
    if gains:
        joined = ', '.join(gains)
        text += choose(lang,
            f'原記録1件で見送り、同じ原記録に保存判断を加えると受理された履歴は{len(gains)}件（{joined}）でした。',
            f' In {len(gains)} histories ({joined}), the original-only choice was to abstain and the choice with the added judgment produced an accepted artifact.')
    return text


def outcome(row, lang):
    if row['accepted']:
        return choose(lang, '受理', 'Accepted')
    if row['final']['decision'] == 'abstain':
        return choose(lang, '見送り', 'Abstained')
    if row['status'] in ('success', 'sql_error_rolled_back') and row['process_completed'] is not None:
        return choose(lang, '不受理', 'Rejected')
    return choose(lang, '判定なし', 'Unavailable')


def render_shiori(data, lang):
    if data is None:
        return ''
    queries = data['queries']
    enabled = next(row for row in queries['two_cues']['semantic'] if row['id'] == 'joint-scene')
    disabled = next(row for row in queries['two_cues_convergence_off']['semantic'] if row['id'] == 'joint-scene')
    default = queries['default_parser']
    count = sum(data['reviewed_ingest']['audit']['feature_counts'].values())
    summary = choose(lang,
        f'別の動作確認として、合流するよう設計した日本語の5場面を枝織v0.2で実際に検索しました。標準解析では意味候補が{len(default["semantic"])}件、原文の文字一致が{len(default["literal"])}件でした。語彙と特徴をレビューした状態では特徴が{count}件あり、「青い封筒」は控室を経由し、「木製の切符」はチャイムを経由して、同じ「控室でチャイムを聞いた。」へ届きました。同じ2語の検索で、合流を切ると対象のスコアは{enabled["score"]:.10f}から{disabled["score"]:.10f}へ下がり、全体順位も{enabled["rank"]}位から{disabled["rank"]}位へ下がりました。後者は同点を順位規則で並べた位置です。',
        f'A separate SHIORI v0.2 check searched five engineered Japanese scenes. Default parsing returned {len(default["semantic"])} semantic candidates and {len(default["literal"])} literal match. With reviewed terms and {count} indexed features, a blue envelope led via a waiting room and a wooden ticket led via a chime to the same scene of hearing a chime in the waiting room. For the same two-cue query, disabling convergence lowered its score from {enabled["score"]:.10f} to {disabled["score"]:.10f} and its rank from {enabled["rank"]} to {disabled["rank"]} after tie-breaking.')
    note = choose(lang,
        '合流ありでは対象は連想で得た候補の首位でした。全体では直接一致の2場面が先に並び、1件だけ返す設定では対象を取り出せませんでした。検索語を繰り返しても別の経路は増えません。スコアは手掛かり数で正規化するため、合流の寄与は同じ2語の検索で比べています。この結果は管理された5場面での動作確認です。',
        'The target led the associated candidates with convergence enabled. Two direct matches ranked ahead of it overall, so top-one retrieval omitted it. Repeating a term did not add a distinct route. Because scores are normalized by cue count, the comparison uses the same two-cue query in each condition. The observation comes from five controlled scenes.')
    link = choose(lang, '枝織の検索結果と経路（JSON）', 'SHIORI query outputs and routes (JSON)')
    title = choose(lang, '枝織の手掛かりはどこで合流したか', 'Where SHIORI converged on one scene')
    return section('shiori', title, f'<p>{summary}</p><p>{note}</p><p><a href="../../{SHIORI_DATA}" download>{link}</a></p>')


def render(data, lang, shiori=None):
    options = labels(lang)
    indexed = {(row['world_id'], row['arm']): row for row in data['rows']}
    history_rows = [
        (case['world_id'], *(outcome(indexed[case['world_id'], arm], lang) for arm in ARMS))
        for case in sorted(data['cases'], key=lambda case: case['world_id'])
    ]
    outcomes = table(choose(lang, '6履歴の対応比較', 'Matched observations across six histories'),
                     (choose(lang, '履歴', 'History'), *options), history_rows)
    outcomes = f'<p>{interpretation(data, lang)}</p>' + outcomes
    design = choose(lang,
        'キーのグループ化とSQLite取り込みから3履歴ずつを取り上げ、同じ版の新しい課題を用意しました。1件の両条件には事前に選んだ同じ原記録を渡し、一方にはLREの保存判断を添えました。比較用の条件には原記録6件を渡しました。各条件のAIは操作を事前に試せません。選択を固定し、実行を選んだ操作を一度ずつ行いました。',
        'The study created a new task on the same version for each of six histories, three for key grouping and three for SQLite import. Both one-record conditions received the same preselected original, and one also received the archived LRE judgment. The comparison condition received all six originals. Contexts could not test operations beforehand. The study froze the choices and executed each selected operation once.')
    limit = choose(lang,
        '6履歴での比較です。判断には複数の過去記録に基づく情報が含まれ、数えているのは提示した原記録の件数です。所要時間、トークン量、枝織による原記録選択はこの比較の測定範囲外です。',
        'The comparison covers these six histories. A judgment can draw on multiple archived records. The budget counts originals presented. Time, token use and selection of originals by SHIORI are outside this comparison.')
    choice_rows = [
        (row['id'], row['world_id'], options[ARMS.index(row['arm'])], row['final']['operation'] or '—', outcome(row, lang))
        for row in data['rows']
    ]
    caption = choose(lang, '全18件の選択と実行結果', 'All 18 choices and work results')
    choices = table(caption, (
        choose(lang, '選択', 'Choice'), choose(lang, '履歴', 'History'), choose(lang, '条件', 'Condition'),
        choose(lang, '操作', 'Operation'), choose(lang, '結果', 'Outcome'),
    ), choice_rows)
    choices += '\n'.join(detail(f"{row['id']} / {row['world_id']} / {options[ARMS.index(row['arm'])]}", row) for row in data['rows'])
    cases = '\n'.join(detail(case['world_id'], case) for case in data['cases'])
    provenance = f'<p>{limit}</p><p><a href="../../{DATA}" download>{choose(lang, "公開データ（JSON）", "Public data (JSON)")}</a> · <a href="../../{PRIOR}">{choose(lang, "原記録・保存判断の公開資料", "Archived original records and judgments")}</a></p>'
    provenance += detail(choose(lang, '手順と監査のハッシュ', 'Protocol and audit digests'), {
        'protocol_sha256': data['protocol_sha256'], 'prior_public_sha256': data['prior_public_sha256'], 'audit': data['audit'],
    })
    results = '../../results.html' if lang == 'ja' else '../../results.en.html'
    filename = 'index.html' if lang == 'ja' else 'en.html'
    previous = f'../../{prior_publication.STUDY}{filename}'
    design += f' <a href="{previous}">{choose(lang, "11月27日の前回結果", "November 27 results")}</a>'
    canonical = BASE + STUDY + ('' if lang == 'ja' else 'en.html')
    ja_current = ' aria-current="page"' if lang == 'ja' else ''
    en_current = ' aria-current="page"' if lang == 'en' else ''
    shiori_nav = f'<a href="#shiori">{choose(lang, "枝織の動作確認", "SHIORI check")}</a>' if shiori is not None else ''
    return f'''<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title(lang)} — LUX SPIRIA Results</title>
<meta name="description" content="{escape(finding(data, lang))}">
<meta name="theme-color" content="#090d12">
<link rel="canonical" href="{canonical}">
<link rel="alternate" hreflang="ja" href="{BASE + STUDY}">
<link rel="alternate" hreflang="en" href="{BASE + STUDY}en.html">
<link rel="icon" type="image/png" href="../../assets/favicon-32.png">
<link rel="apple-touch-icon" href="../../assets/apple-touch-icon.png">
<link rel="stylesheet" href="../../site.css">
<style>
.study-detail details {{ margin-block: .7rem; padding: .8rem 1rem; border: 1px solid var(--line); background: var(--panel-soft) }}
.study-detail summary {{ cursor: pointer; overflow-wrap: anywhere }}
.study-detail pre {{ white-space: pre-wrap; overflow-wrap: anywhere; font: .8rem/1.6 var(--mono); color: var(--muted) }}
</style>
</head>
<body><a class="skip-link" href="#main">{choose(lang, '本文へ', 'Skip to content')}</a><div class="page">
<header class="masthead">
<a class="brand" href="{results}" aria-label="LUX SPIRIA Results"><img src="../../assets/lux-symbol.png" alt="" width="44" height="44"><span class="brand-wordmark">LUX SPIRIA<span class="brand-subtitle">RESEARCH RESULTS</span></span></a>
<nav aria-label="{choose(lang, '主なページ', 'Main navigation')}"><a href="{results}#studies">{choose(lang, '研究結果', 'Studies')}</a>{shiori_nav}<a href="#choices">{choose(lang, '全18件', 'All 18 choices')}</a><span class="lang"><a href="index.html" lang="ja"{ja_current}>日本語</a><span aria-hidden="true">/</span><a href="en.html" lang="en"{en_current}>EN</a></span></nav>
</header>
<main id="main" class="study-detail">
<section class="study-hero"><time datetime="{DATE}">{DATE}</time><h1>{title(lang)}</h1></section>
<div class="finding-callout"><p>{finding(data, lang)}</p></div>
{section('design', choose(lang, '比較の方法', 'Study design'), f'<p>{design}</p>')}
{section('results', choose(lang, '成果物の比較', 'Artifact outcomes'), outcomes)}
{render_shiori(shiori, lang)}
{section('choices', choose(lang, '選択・根拠と課題入力', 'Choices, reasons and task inputs'), choices + cases)}
{section('evidence', choose(lang, '公開データと測定範囲', 'Data and scope'), provenance)}
</main>
<footer class="footer"><nav aria-label="{choose(lang, '資料と規約', 'Resources and terms')}"><a href="{results}">{choose(lang, '研究結果', 'Study archive')}</a><a href="../../LICENSE">License / LSP-1.0</a></nav></footer>
</div></body></html>
'''


def integrate_listing(html, lang, data):
    html = PANEL.sub('', html)
    previous = prior_publication.SITE_MARKER.search(html)
    require(previous is not None, 'Previous follow-up missing from archive')
    link = STUDY + ('index.html' if lang == 'ja' else 'en.html')
    panel = f'{MARKER} aria-labelledby="one-record-followup-title"><time datetime="{DATE}">{DATE}</time><h2 id="one-record-followup-title"><a href="{link}">{title(lang)}</a></h2><p>{finding(data, lang)}</p></aside>\n'
    return html[:previous.start()] + panel + html[previous.start():]


def integrate_readme(text, data, shiori=None):
    shiori_link = f' / [SHIORI check JSON]({SHIORI_DATA})' if shiori is not None else ''
    shiori_cli = ' --shiori-resonance /absolute/path/to/reviewed-shiori.json' if shiori is not None else ''
    block = f'''{README_START}
## Saved judgment with one original record — {DATE}

[日本語]({BASE + STUDY}) / [English]({BASE + STUDY}en.html) / [Public JSON]({DATA}){shiori_link}

{finding(data, 'en')} All 18 choices, outcomes, inputs, and limits are recorded in the dated pages.

Rebuild from an independently approved public export:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -B tools/build_pages.py --one-record /absolute/path/to/approved-public-export.json{shiori_cli}
```
{README_END}
'''
    markers = re.compile(re.escape(README_START) + '.*?' + re.escape(README_END) + r'\n', re.S)
    if README_START in text or README_END in text:
        require(text.count(README_START) == text.count(README_END) == 1, 'Unexpected README markers')
        text, changed = markers.subn(lambda _: block, text)
        require(changed == 1, 'Malformed README block')
        return text
    return text + '\n' + block


def integrate_sitemap(text):
    require(text.count('</urlset>') == 1, 'Missing sitemap closure')
    for url in (BASE + STUDY, BASE + STUDY + 'en.html'):
        entry = f'  <url><loc>{url}</loc></url>\n'
        require(text.count(entry) <= 1, 'Duplicate study sitemap location')
        if entry not in text:
            text = text.replace('</urlset>', entry + '</urlset>', 1)
    return text


def prepare_updates(root=ROOT, source=None, shiori_source=None):
    loaded = read_export(root, source)
    if loaded is None:
        require(shiori_source is None, 'Install the audited one-record export first')
        return {}
    data, raw = loaded
    updates = {DATA: raw}
    shiori = None
    shiori_path = Path(shiori_source) if shiori_source is not None else root / SHIORI_DATA
    if shiori_source is not None or shiori_path.exists() or shiori_path.is_symlink():
        require(shiori_path.is_file() and not shiori_path.is_symlink(), 'SHIORI export must be a regular file')
        shiori_bytes = shiori_path.read_bytes()
        require(sha256(shiori_bytes).hexdigest() == SHIORI_APPROVED_SHA256, 'SHIORI export differs from the reviewed bytes')
        shiori = json.loads(shiori_bytes)
        updates[SHIORI_DATA] = shiori_bytes
    prior_data = prior_publication.installed_data(root)
    require(prior_data is not None, 'Previous follow-up data missing')
    for lang, filename, listing in (('ja', 'index.html', 'results.html'), ('en', 'en.html', 'results.en.html')):
        updates[STUDY + filename] = render(data, lang, shiori).encode()
        html = integrate_listing((root / listing).read_text(), lang, data)
        updates[listing] = prior_publication.integrate_listing(html, lang, prior_data).encode()
    updates['README.md'] = integrate_readme((root / 'README.md').read_text(), data, shiori).encode()
    updates['sitemap.xml'] = integrate_sitemap((root / 'sitemap.xml').read_text()).encode()
    return updates


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--one-record', required=True, type=Path, help='Independently approved public export')
    parser.add_argument('--shiori-resonance', type=Path, help='Independently reviewed SHIORI probe export')
    args = parser.parse_args()
    apply_updates(prepare_updates(source=args.one_record, shiori_source=args.shiori_resonance))
