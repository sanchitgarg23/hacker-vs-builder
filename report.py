"""Writes report.html from the saved state of a run."""
from html import escape

GROUPS = [
    ("open", "Still open", "Proven bugs that are not repaired yet."),
    ("fixed", "Fixed", "Proven bugs whose tests now pass."),
    ("waiting", "Being checked", "Reported, but not proven and judged yet."),
    ("duplicate", "Duplicates", "Same cause as another bug, so not counted again."),
    ("false_alarm", "False alarms", "Not proven, or not really wrong."),
]

STYLE = """
body { font: 16px/1.5 system-ui, sans-serif; max-width: 60rem; margin: 2rem auto; padding: 0 1rem; color: #1d2733; background: #fff; }
h1 { font-size: 1.5rem; margin-bottom: .25rem; } h2 { font-size: 1.15rem; margin-top: 2rem; }
.muted { color: #5b6775; } .notice { background: #fdf0ec; border: 1px solid #e5b9aa; padding: .75rem 1rem; border-radius: 6px; }
.totals { display: grid; grid-template-columns: repeat(auto-fit, minmax(9rem, 1fr)); gap: .75rem; padding: 0; margin: 1.5rem 0; }
.totals div { border: 1px solid #d8dee5; border-radius: 6px; padding: .75rem 1rem; }
.totals dt { color: #5b6775; } .totals dd { margin: 0; font-size: 1.75rem; font-variant-numeric: tabular-nums; }
.wide { overflow-x: auto; } table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; vertical-align: top; padding: .45rem .75rem .45rem 0; border-bottom: 1px solid #e4e9ee; }
details { border-bottom: 1px solid #e4e9ee; padding: .5rem 0; } summary { cursor: pointer; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; background: #f5f7f9; padding: .75rem; border-radius: 6px; font-size: .85rem; }
@media (prefers-color-scheme: dark) {
  body { color: #e3e8ed; background: #14191f; } .muted, .totals dt { color: #9aa7b4; } pre { background: #1f262e; }
  .totals div, th, td, details { border-color: #333d48; } .notice { background: #3a231d; border-color: #7a4636; }
}
"""


def group(finding):
    return "waiting" if finding["status"] in ("new", "proven") else finding["status"]


def counts(state):
    status = [f["status"] for f in state["findings"]]
    return {
        "proven": status.count("open") + status.count("fixed"),
        "fixed": status.count("fixed"),
        "open": status.count("open"),
        "false_alarms": status.count("false_alarm"),
        "duplicates": status.count("duplicate"),
    }


def table(heads, rows):
    head = "".join(f"<th scope='col'>{escape(h)}</th>" for h in heads)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(c))}</td>" for c in row) + "</tr>" for row in rows)
    return f"<div class='wide'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def finding_html(finding):
    extra = f"Same as {finding['duplicate_of']}. " if finding.get("duplicate_of") else ""
    return (
        f"<details><summary>{escape(finding['title'])} "
        f"<span class='muted'>({escape(finding['agent'])}, round {finding['round']})</span></summary>"
        f"<p>{escape(extra + finding['reason'])}</p><p class='muted'>Test: bugs/{escape(finding['file'])}</p>"
        f"<pre>{escape(finding.get('detail', ''))}</pre></details>"
    )


def write_report(path, state):
    total = counts(state)
    live = state["status"] == "running"
    parts = [
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width, initial-scale=1'>",
        "<meta http-equiv='refresh' content='5'>" if live else "",
        f"<title>Hacker vs Builder report</title><style>{STYLE}</style></head><body>",
        f"<h1>{escape(state['idea'])}</h1>",
        f"<p class='muted'>{escape(state['status'].capitalize())}, round {state['round']}. "
        f"Last update {escape(state.get('updated', '').replace('T', ' '))}. {escape(state['now'])}</p>",
        f"<p class='notice'>{escape(state['message'])}</p>" if state["message"] else "",
        "<dl class='totals'>",
    ]
    for label, key in [
        ("Bugs proven", "proven"),
        ("Bugs fixed", "fixed"),
        ("Still open", "open"),
        ("False alarms", "false_alarms"),
    ]:
        parts.append(f"<div><dt>{label}</dt><dd>{total[key]}</dd></div>")
    parts.append("</dl>")
    for key, title, note in GROUPS:
        chosen = [f for f in state["findings"] if group(f) == key]
        if chosen:
            parts.append(f"<h2>{title}: {len(chosen)}</h2><p class='muted'>{note}</p>")
            parts += [finding_html(f) for f in chosen]
    if state["features"]:
        parts.append("<h2>Feature tests</h2>" + table(["Test file", "Result"], state["features"].items()))
    if state["repairs"]:
        rows = [
            (r["round"], r["try"], "kept" if r["kept"] else "thrown away", r.get("reason", "")) for r in state["repairs"]
        ]
        parts.append("<h2>Repairs</h2>" + table(["Round", "Try", "Result", "Why"], rows))
    if state["agents"]:
        parts.append("<h2>What each agent did</h2>")
        for a in state["agents"]:
            result = "finished" if a["ok"] else "did not finish"
            if "reported" in a:
                result += f", {a['reported']} reported"
            parts.append(
                f"<details><summary>Round {a['round']}: {escape(a['agent'])} "
                f"<span class='muted'>({result}, {a['seconds']} seconds)</span></summary>"
                f"<pre>{escape(a.get('summary', ''))}</pre></details>"
            )
    parts.append("</body></html>")
    temporary = path.with_name(path.name + ".new")
    temporary.write_text("\n".join(parts))
    temporary.replace(path)
