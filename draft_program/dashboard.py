"""한 페이지 정적 HTML 통계 대시보드 생성 (SPEC 10절).

- 외부 CDN·폰트·스크립트 없음. 인라인 CSS/JS/SVG만 쓰는 가벼운
  정적 페이지라 램 4GB 노트북 브라우저에서 그대로 열린다.
- 기간 탭(최근 7일 / 최근 30일) × 블로그 탭(전체 + 4곳).
- 각 숫자 옆에 출처와 수집 시각을 표기하고, 수집 실패는 실패로
  표시한다 (숨기거나 옛 숫자로 대체하지 않음).
- 데모 데이터(source="demo")가 섞여 있으면 상단에 배너를 띄운다.
- 동적 문자열은 전부 html.escape 한다. 링크는 http/https만 허용.
"""
from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from .blogs import BLOGS_INFO
from .stats import REFERRER_KEYS, aggregate, load_store

_PERIODS = (7, 30)


def _esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def _fmt(value) -> str:
    return f"{int(value or 0):,}"


def _safe_url(url: str) -> str:
    text = str(url or "").strip()
    if text.startswith(("https://", "http://")):
        return _esc(text)
    return "#"


def _change_text(summary: dict, metric: str) -> str:
    """전기간 대비 증감 문구. 전기간 0이면 비율 대신 상태를 적는다."""
    diff = summary[f"{metric}_change"]
    pct = summary[f"{metric}_change_pct"]
    sign = "+" if diff > 0 else ""
    if pct is None:
        if summary[f"prev_{metric}"] == 0 and summary[metric] == 0:
            return "변화 없음 (전기간 0)"
        return f"{sign}{_fmt(diff)} (전기간 0, 신규)"
    return f"{sign}{pct:.1f}% ({sign}{_fmt(diff)})"


def _source_note(summary: dict) -> str:
    """숫자 옆 출처·수집 시각. 데이터가 없으면 없다고 적는다."""
    if not summary["sources"]:
        return "출처: 없음 (이 기간 데이터 없음)"
    sources = ", ".join(summary["sources"])
    collected = summary["latest_collected_at"] or "시각 미기록"
    return f"출처: {sources} · 마지막 수집: {collected}"


def _trend_svg(daily: list[dict]) -> str:
    """날짜별 조회수 막대 (인라인 SVG)."""
    width, height = 640, 190
    pad_left, pad_right, pad_top, pad_bottom = 8, 8, 22, 26
    chart_w = width - pad_left - pad_right
    chart_h = height - pad_top - pad_bottom
    max_views = max((d["views"] for d in daily), default=0)
    n = max(len(daily), 1)
    slot = chart_w / n
    bar_w = max(2.0, slot * 0.68)
    parts = [
        f'<svg viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="날짜별 조회수 추이" class="trend">',
        f'<text x="{pad_left}" y="14" class="svg-label">'
        f'최대 {_fmt(max_views)}회</text>',
    ]
    baseline = pad_top + chart_h
    parts.append(
        f'<line x1="{pad_left}" y1="{baseline}" x2="{width - pad_right}" '
        f'y2="{baseline}" class="svg-axis"/>')
    for i, day in enumerate(daily):
        bar_h = (day["views"] / max_views * chart_h) if max_views else 0
        x = pad_left + i * slot + (slot - bar_w) / 2
        y = baseline - bar_h
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" '
            f'height="{bar_h:.1f}" rx="2" class="svg-bar">'
            f'<title>{_esc(day["date"])} 조회수 {_fmt(day["views"])}회 · '
            f'방문자 {_fmt(day["visitors"])}명</title></rect>')
    # 날짜 라벨은 처음·가운데·끝만 (30일이면 다 쓰면 겹친다)
    label_idx = sorted({0, n // 2, n - 1}) if daily else []
    for i in label_idx:
        x = pad_left + i * slot + slot / 2
        parts.append(
            f'<text x="{x:.1f}" y="{height - 8}" text-anchor="middle" '
            f'class="svg-label">{_esc(daily[i]["date"][5:])}</text>')
    if not max_views:
        parts.append(
            f'<text x="{width // 2}" y="{pad_top + chart_h // 2}" '
            f'text-anchor="middle" class="svg-label">'
            f'이 기간 조회수 데이터 없음</text>')
    parts.append("</svg>")
    return "".join(parts)


def _referrer_bars(summary: dict) -> str:
    rows = []
    for key in REFERRER_KEYS:
        count = summary["referrers"][key]
        ratio = summary["referrer_ratios"][key]
        rows.append(
            '<div class="ref-row">'
            f'<span class="ref-label">{_esc(key)}</span>'
            '<span class="ref-track">'
            f'<span class="ref-fill" style="width:{ratio * 100:.1f}%">'
            '</span></span>'
            f'<span class="ref-value">{ratio * 100:.1f}% '
            f'({_fmt(count)})</span></div>')
    return "".join(rows)


def _top_posts(summary: dict, show_blog: bool) -> str:
    if not summary["top_posts"]:
        return '<p class="muted">인기 글 데이터 없음</p>'
    items = []
    for rank, post in enumerate(summary["top_posts"], 1):
        blog_name = BLOGS_INFO[post["blog"]].name \
            if post["blog"] in BLOGS_INFO else post["blog"]
        blog_part = f' <span class="muted">· {_esc(blog_name)}</span>' \
            if show_blog else ""
        items.append(
            f'<li><span class="rank">{rank}</span> '
            f'<a href="{_safe_url(post["url"])}">{_esc(post["title"])}</a>'
            f'{blog_part} '
            f'<strong>{_fmt(post["views"])}회</strong></li>')
    return f'<ol class="top-posts">{"".join(items)}</ol>'


def _failed_box(failed: list[dict], title: str = "수집 실패") -> str:
    """실패는 숨기지 않고 출처·시각·사유와 함께 표시한다."""
    if not failed:
        return ""
    items = []
    for record in failed:
        blog_name = BLOGS_INFO[record["blog"]].name \
            if record["blog"] in BLOGS_INFO else record["blog"]
        items.append(
            f'<li><strong>{_esc(blog_name)}</strong> '
            f'({_esc(record["source"])}) — {_esc(record["date"])} 기준, '
            f'수집 시도 {_esc(record["collected_at"] or "시각 미기록")}: '
            f'{_esc(record["error"] or "사유 미기록")}</li>')
    return (f'<div class="failed-box"><h3>{_esc(title)} '
            f'{len(failed)}곳</h3><ul>{"".join(items)}</ul>'
            '<p class="muted">실패한 출처의 숫자는 합계에 넣지 않았고, '
            '옛 숫자로 대체하지 않았습니다.</p></div>')


def _blog_panel(days: int, key: str, name: str, summary: dict,
                failed: list[dict], active: bool) -> str:
    hidden = "" if active else " hidden"
    return f"""
<section class="panel" id="panel-{days}-{_esc(key)}"
         data-panel-group="blog-{days}"{hidden}>
  <div class="panel-head">
    <h3>{_esc(name)}</h3>
    <p class="source-note">{_esc(_source_note(summary))}</p>
  </div>
  <div class="metric-row">
    <div><span class="metric-label">조회수</span>
      <strong>{_fmt(summary['views'])}</strong>
      <span class="muted">전기간 대비 {_esc(_change_text(summary, 'views'))}</span></div>
    <div><span class="metric-label">방문자</span>
      <strong>{_fmt(summary['visitors'])}</strong>
      <span class="muted">전기간 대비 {_esc(_change_text(summary, 'visitors'))}</span></div>
  </div>
  <h4>날짜별 추이 (조회수)</h4>
  {_trend_svg(summary['daily'])}
  <h4>유입경로 비율</h4>
  {_referrer_bars(summary)}
  <p class="source-note">{_esc(_source_note(summary))}</p>
  <h4>인기 글 상위 5</h4>
  {_top_posts(summary, show_blog=(key == 'all'))}
  <p class="source-note">{_esc(_source_note(summary))}</p>
  {_failed_box(failed)}
</section>"""


def _period_section(records: list[dict], days: int, active: bool) -> dict:
    agg = aggregate(records, days)
    total = agg["total"]
    hidden = "" if active else " hidden"
    note = _esc(_source_note(total))
    cards = f"""
<div class="cards">
  <div class="card"><span class="metric-label">최근 {days}일 총 조회수</span>
    <strong class="card-value">{_fmt(total['views'])}</strong>
    <span class="muted">전기간 대비 {_esc(_change_text(total, 'views'))}</span>
    <span class="source-note">{note}</span></div>
  <div class="card"><span class="metric-label">최근 {days}일 총 방문자</span>
    <strong class="card-value">{_fmt(total['visitors'])}</strong>
    <span class="muted">전기간 대비 {_esc(_change_text(total, 'visitors'))}</span>
    <span class="source-note">{note}</span></div>
  <div class="card"><span class="metric-label">전기간 대비 증감 (조회수)</span>
    <strong class="card-value">{_esc(_change_text(total, 'views'))}</strong>
    <span class="muted">전기간 {_esc(agg['prev_start_date'])} ~ {_esc(agg['prev_end_date'])}
      조회수 {_fmt(total['prev_views'])}회</span>
    <span class="source-note">{note}</span></div>
  <div class="card"><span class="metric-label">수집 실패 출처</span>
    <strong class="card-value">{_fmt(agg['failed_source_count'])}곳</strong>
    <span class="muted">{'아래 실패 목록 확인' if agg['failed'] else '실패 없음'}</span>
    <span class="source-note">{note}</span></div>
</div>"""

    tabs = [("all", "전체")] + [(key, info.name)
                                for key, info in BLOGS_INFO.items()]
    tab_buttons = "".join(
        f'<button type="button" class="tab{" active" if i == 0 else ""}" '
        f'data-tab-group="blog-{days}" data-target="panel-{days}-{_esc(key)}" '
        f'aria-selected="{"true" if i == 0 else "false"}">{_esc(name)}</button>'
        for i, (key, name) in enumerate(tabs))
    panels = [_blog_panel(days, "all", "전체 블로그", total,
                          agg["failed"], active=True)]
    for key, info in BLOGS_INFO.items():
        summary = agg["blogs"][key]
        panels.append(_blog_panel(days, key, info.name, summary,
                                  summary["failed"], active=False))

    section = f"""
<section id="period-{days}" data-panel-group="period"{hidden}>
  <p class="muted">기간 {_esc(agg['start_date'])} ~ {_esc(agg['end_date'])}
    (기준일 {_esc(agg['end_date'])}) · 전기간
    {_esc(agg['prev_start_date'])} ~ {_esc(agg['prev_end_date'])}</p>
  {cards}
  {_failed_box(agg['failed'])}
  <nav class="tabs" aria-label="블로그 선택">{tab_buttons}</nav>
  {''.join(panels)}
</section>"""
    return {"html": section, "agg": agg}


_CSS = """
:root{--bg:#f6f7f9;--surface:#ffffff;--text:#17202b;--muted:#5b6b7d;
--border:#d9e0e8;--accent:#2563eb;--accent-soft:#dbeafe;--warn-bg:#fef3c7;
--warn-text:#92400e;--fail-bg:#fee2e2;--fail-text:#991b1b}
@media (prefers-color-scheme:dark){:root{--bg:#11161d;--surface:#1a222d;
--text:#e8eef5;--muted:#9fb0c3;--border:#2e3b4a;--accent:#60a5fa;
--accent-soft:#1e3a5f;--warn-bg:#453208;--warn-text:#fcd34d;
--fail-bg:#451a1a;--fail-text:#fca5a5}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);
font-family:-apple-system,"Segoe UI","Malgun Gothic",sans-serif;
line-height:1.5}
main{max-width:960px;margin:0 auto;padding:16px}
h1{font-size:1.4rem;margin:8px 0 4px}h3{margin:0}h4{margin:18px 0 8px}
.muted{color:var(--muted);font-size:.9rem}
.demo-banner{background:var(--warn-bg);color:var(--warn-text);
border:1px solid var(--warn-text);border-radius:10px;padding:10px 14px;
font-weight:700;margin:12px 0}
.tabs{display:flex;flex-wrap:wrap;gap:6px;margin:14px 0}
.tab{border:1px solid var(--border);background:var(--surface);
color:var(--text);border-radius:999px;padding:7px 16px;cursor:pointer;
font-size:.95rem}
.tab.active{background:var(--accent);border-color:var(--accent);color:#fff}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));
gap:10px;margin:12px 0}
.card{background:var(--surface);border:1px solid var(--border);
border-radius:12px;padding:14px;display:flex;flex-direction:column;gap:4px}
.card-value{font-size:1.5rem}
.metric-label{color:var(--muted);font-size:.85rem}
.source-note{color:var(--muted);font-size:.78rem}
.panel{background:var(--surface);border:1px solid var(--border);
border-radius:12px;padding:16px}
.panel-head{display:flex;flex-wrap:wrap;justify-content:space-between;
gap:6px;align-items:baseline}
.metric-row{display:flex;flex-wrap:wrap;gap:24px;margin:10px 0}
.metric-row strong{font-size:1.25rem;margin:0 6px}
.trend{width:100%;height:auto;display:block}
.svg-bar{fill:var(--accent)}.svg-axis{stroke:var(--border)}
.svg-label{fill:var(--muted);font-size:12px}
.ref-row{display:flex;align-items:center;gap:10px;margin:6px 0}
.ref-label{width:64px;flex:none}
.ref-track{flex:1;background:var(--accent-soft);border-radius:6px;
height:16px;overflow:hidden}
.ref-fill{display:block;height:100%;background:var(--accent)}
.ref-value{width:130px;flex:none;text-align:right;font-size:.9rem}
.top-posts{list-style:none;margin:0;padding:0}
.top-posts li{padding:7px 0;border-bottom:1px solid var(--border);
overflow-wrap:anywhere}
.top-posts a{color:var(--accent);text-decoration:none}
.rank{display:inline-block;width:1.4em;font-weight:700;color:var(--muted)}
.failed-box{background:var(--fail-bg);color:var(--fail-text);
border:1px solid var(--fail-text);border-radius:12px;padding:12px 16px;
margin:12px 0}
.failed-box ul{margin:8px 0;padding-left:18px}
footer{margin:20px 0 8px}
@media (max-width:560px){main{padding:10px}.ref-value{width:104px}
.metric-row{gap:12px}.card-value{font-size:1.25rem}}
"""

_JS = """
document.querySelectorAll('[data-tab-group]').forEach(function(btn){
  btn.addEventListener('click',function(){
    var group=btn.getAttribute('data-tab-group');
    document.querySelectorAll('[data-tab-group="'+group+'"]')
      .forEach(function(b){b.classList.remove('active');
        b.setAttribute('aria-selected','false');});
    btn.classList.add('active');
    btn.setAttribute('aria-selected','true');
    document.querySelectorAll('[data-panel-group="'+group+'"]')
      .forEach(function(p){p.hidden=(p.id!==btn.getAttribute('data-target'));});
  });
});
"""


def render_dashboard(records: list[dict], days: int = 7) -> str:
    """레코드 목록으로 완전한 HTML 문서 문자열을 만든다.

    최근 7일/30일 두 섹션을 모두 넣고 JS 탭으로 전환한다.
    ``days``는 처음 보여줄 기간(7 또는 30).
    """
    if days not in _PERIODS:
        raise ValueError(f"days는 {_PERIODS} 중 하나여야 합니다: {days}")
    sections = {d: _period_section(records, d, active=(d == days))
                for d in _PERIODS}
    is_demo = any(s["agg"]["is_demo"] for s in sections.values())
    generated = datetime.now().isoformat(timespec="seconds")
    period_tabs = "".join(
        f'<button type="button" class="tab{" active" if d == days else ""}" '
        f'data-tab-group="period" data-target="period-{d}" '
        f'aria-selected="{"true" if d == days else "false"}">'
        f'최근 {d}일</button>'
        for d in _PERIODS)
    demo_banner = (
        '<div class="demo-banner">데모 데이터 — 아래 숫자는 실제 통계가 '
        '아닌 샘플입니다.</div>' if is_demo else "")
    empty_note = (
        '<p class="muted">아직 수집된 통계가 없습니다. 통계 새로고침을 '
        '누르거나 import_records로 데이터를 가져오세요.</p>'
        if not records else "")

    return f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>블로그 통계 대시보드</title>
<style>{_CSS}</style>
</head>
<body>
<main>
<h1>블로그 통계 대시보드</h1>
<p class="muted">부의 캔버스 · 원더코드 · 낙찰해적단 · 바디 리바이브
(읽기 전용, 수집은 하루 1회 이하 버튼을 눌렀을 때만)</p>
{demo_banner}
{empty_note}
<nav class="tabs" aria-label="기간 선택">{period_tabs}</nav>
{sections[7]['html']}
{sections[30]['html']}
<footer class="muted">생성 시각 {_esc(generated)} · 숫자는 로컬 파일에만
저장됩니다. 수집 실패 출처는 실패로 표시하며 옛 숫자로 대체하지 않습니다.</footer>
</main>
<script>{_JS}</script>
</body>
</html>
"""


def write_dashboard(store_path, out_path, days: int = 7) -> Path:
    """저장 파일(store_path)을 읽어 대시보드 HTML을 out_path에 쓴다."""
    records = load_store(store_path)
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_dashboard(records, days=days), encoding="utf-8")
    return out
