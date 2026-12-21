"""
public_site.py
--------------
Builds ONE self-contained web page (index.html, data embedded, no logins, no external
files) that anyone can open to browse the Asian Rankings: Men / Women tabs, search,
federation filter, and a click-to-open breakdown of the counted results.

The page holds only ranking data (names, points, results) - never VIS credentials.
Publish it anywhere that serves static files (e.g. GitHub Pages).
"""
import html
import json
import re
from datetime import date
from typing import Dict, List, Optional

from country_codes import excel_code
from excel_export import _bucket_label


def _results(lst) -> List[dict]:
    return [{"d": r.end_date.strftime("%d-%b-%Y"), "t": r.tournament_name,
             "k": _bucket_label(r.bucket, r.tournament_name), "m": r.teammate,
             "r": r.rank, "p": r.points} for r in lst]


def _player(name, nf, sc, no=None) -> dict:
    return {"no": no or "", "n": name, "nf": excel_code(nf), "fivb": sc.fivb_total, "avc": sc.avc_total,
            "fr": _results(sc.fivb_selected), "ar": _results(sc.avc_selected)}


def explain_dict(template: Optional[dict], mode: str, min_points: int = 0, both: bool = False) -> dict:
    """The numbers behind the 'How the ranking works' page (taken from the scoring template used)."""
    t = template or {}
    return {
        "days": t.get("lookback_days", 365),
        "nf": t.get("fivb_side", {}).get("max_events", 4),
        "na": t.get("avc_side", {}).get("max_events", 4),
        "champ": t.get("avc_side", {}).get("caps", {}).get("championship"),
        "glob": (t.get("global_cap_groups") or [{}])[0].get("limit"),
        "mode": mode, "min": min_points, "both": both,
    }


def ranking_to_dict(rid: str, name: str, rows_by_gender: Dict[str, List[dict]], ranking_date: date,
                    description: str = "", mode: str = "player",
                    template: Optional[dict] = None, min_points: int = 0) -> dict:
    """One ranking of the site. kind='team' = pairs ranked by combined points."""
    def teams_of(rows):
        out = {}
        for g in ("Men", "Women"):
            out[g] = [{
                "rank": r["rank"], "nf": excel_code(r["nf"]), "total": r["total"],
                "events": r.get("events"), "last": r["last"].strftime("%d-%b-%Y") if r.get("last") else "",
                "p": [_player(r["p1"], r["p1_nf"], r["s1"], r.get("p1_no")),
                      _player(r["p2"], r["p2_nf"], r["s2"], r.get("p2_no"))],
            } for r in rows.get(g, [])]
        return out
    teams = teams_of(rows_by_gender)
    alt = getattr(rows_by_gender, "alt", None)      # the same ranking in the other method
    sim = getattr(rows_by_gender, "sim", None)      # data for "try your own pair"
    players = {}
    for g in ("Men", "Women"):
        seen = {}
        for r in rows_by_gender.get(g, []):
            for no, nm, nf, key, inn in ((r.get("p1_no"), r["p1"], r["p1_nf"], "w1", r.get("p1_in", True)),
                                         (r.get("p2_no"), r["p2"], r["p2_nf"], "w2", r.get("p2_in", True))):
                w = r.get(key)
                if w is None or not inn:
                    continue
                k = no or (nm, nf)
                if k not in seen:
                    seen[k] = _player(nm, nf, w, no)
        lst = sorted(seen.values(), key=lambda x: (-(x["fivb"] + x["avc"]), x["n"]))
        players[g] = [x for x in lst if x["fivb"] + x["avc"] > 0]
    return {"id": rid, "name": name, "description": description, "kind": "team", "players": players,
            "date": ranking_date.strftime("%d %B %Y"), "iso": ranking_date.isoformat(),
            "categories": ["Men", "Women"], "mode": mode, "explain": explain_dict(template, mode, min_points, both=bool(alt)),
            "teams_alt": ({m: teams_of(r) for m, r in alt.items()} if alt else None), "sim": sim, "teams": teams}


def nf_ranking_to_dict(rid: str, name: str, res: dict, cfg: dict, ref: date, start: date, rule: str = "") -> dict:
    """A National Federation ranking (kind='nf'): one row per entry, counted results as chips with the team
    that earned them, and the results that were not counted with the reason."""
    from nf_ranking import type_of
    def item(e, ln):
        return {"p": ln["pts"], "e": e["name"], "d": e["date"].strftime("%d %b %Y"), "t": ln["team"],
                "y": type_of(e), "r": ln["rank"], "why": ln.get("why", "")}
    rows = {}
    for g in ("Men", "Women"):
        out = []
        for r in res.get(g, []):
            n_lines = len(r["events"][0]["lines"]) if r["events"] else 1
            lines = []
            for i in range(n_lines):
                counted = sorted([item(e, e["lines"][i]) for e in r["events"] if e["lines"][i] and e["lines"][i]["sel"]],
                                 key=lambda x: -x["p"])
                other = sorted([item(e, e["lines"][i]) for e in r["events"] if e["lines"][i] and not e["lines"][i]["sel"]],
                               key=lambda x: -x["p"])
                lines.append({"label": r.get("entry") or f"NF {i+1}", "total": r["line_totals"][i] if i < len(r["line_totals"]) else 0,
                              "counted": counted, "other": other})
            out.append({"rank": r["rank"], "nf": excel_code(r["nf"]), "entry": r.get("entry") or "", "total": r["total"],
                        "q": bool(r.get("q")), "lots": bool(r.get("lots")), "lines": lines})
        rows[g] = out
    return {"id": rid, "name": name, "description": "", "kind": "nf", "nfmode": "wch" if cfg.get("mode") == "wch" else "sum",
            "date": ref.strftime("%d %B %Y"), "iso": ref.isoformat(), "categories": ["Men", "Women"],
            "period": f"{start:%d %b %Y} - {ref:%d %b %Y}", "rule": rule or cfg.get("rule_text", ""),
            "explain": None, "nfrows": rows}


def new_site(title: str = "AVC Beach Points Calculator", logo_data_url: Optional[str] = None,
             footer: str = "Points follow the AVC Entry / Seeding points rules.") -> dict:
    return {"title": title, "logo": logo_data_url or "", "footer": footer, "rankings": []}


def add_ranking(site: dict, ranking: dict) -> dict:
    """Replace the ranking with the same id, otherwise append (other rankings are kept)."""
    lst = site.get("rankings", [])
    for i, r in enumerate(lst):
        if r["id"] == ranking["id"]:
            lst[i] = ranking
            break
    else:
        lst.append(ranking)
    site["rankings"] = lst
    return site


def extract_site(html: str) -> Optional[dict]:
    """Read the data back out of an index.html made by this module (to add to it later)."""
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', html, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(1).replace("<\\/", "</"))
    except ValueError:
        return None
    if "rankings" in d:
        return d
    if "teams" in d:      # first version: a single Asian ranking
        r = {"id": "asian-rankings", "name": "Points calculation", "description": "", "kind": "team",
             "date": d.get("date", ""), "iso": "", "categories": ["Men", "Women"], "teams": d["teams"]}
        return {"title": d.get("title", "AVC Beach Points Calculator"), "logo": d.get("logo", ""),
                "footer": d.get("footer", ""), "rankings": [r]}
    return None


def _meta(site: dict) -> dict:
    """Flags (inline SVG data URLs) and zones for the federations that appear in the rankings."""
    from urllib.parse import quote
    from flag_data import NF_TO_ISO2, ZONES, ZONE_COLORS, FLAG_SVG
    nfs = set()
    for r in site.get("rankings", []):
        for lst in (r.get("nfrows") or {}).values():
            nfs.update(x["nf"] for x in lst)
        for lst in (r.get("teams") or {}).values():
            for t in lst:
                nfs.add(t["nf"])
                nfs.update(p["nf"] for p in t["p"])
    zone_of = {nf: z for z, members in ZONES.items() for nf in members}
    flag, zone = {}, {}
    for nf in nfs:
        iso = NF_TO_ISO2.get(nf)
        if iso in FLAG_SVG:
            flag[nf] = "data:image/svg+xml;utf8," + quote(FLAG_SVG[iso])
        zone[nf] = zone_of.get(nf, "Other")
    used = [z for z in list(ZONES) + ["Other"] if z in set(zone.values())]
    return {"flag": flag, "zone": zone,
            "zones": [{"name": z, "color": ZONE_COLORS.get(z, "#6b7280")} for z in used]}


def build_site_html(site: dict) -> str:
    site = dict(site, meta=_meta(site))
    blob = json.dumps(site, ensure_ascii=False).replace("</", "<\\/")
    return _TEMPLATE.replace("__DATA__", blob).replace("__TITLE__", site["title"].replace("<", "&lt;"))


def build_public_html(rows_by_gender, ranking_date, title="Asian Beach Volleyball Team Rankings",
                      logo_data_url=None, footer="Points follow the AVC Entry / Seeding points rules."):
    """Single-ranking convenience wrapper (kept for compatibility)."""
    site = new_site(title, logo_data_url, footer)
    add_ranking(site, ranking_to_dict("asian-rankings", "Asian Rankings", rows_by_gender, ranking_date))
    return build_site_html(site)


def build_explainer_html(site: dict) -> str:
    """The separate 'How the ranking works' page (how-it-works.html), made from the same data."""
    data = {"title": site.get("title", ""), "logo": site.get("logo", ""),
            "rankings": [{"id": r["id"], "name": r["name"], "date": r["date"], "explain": r.get("explain")}
                         for r in site.get("rankings", []) if r.get("kind") != "nf"]}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return _EXPLAIN.replace("__TITLE__", html.escape(site.get("title", "Rankings")) + " - How the points are calculated") \
                   .replace("__DATA__", blob)


_EXPLAIN = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#f3f5f9;--card:#fff;--ink:#121722;--mute:#5b6676;--line:#e2e6ee;--accent:#0b2f6b;--accent2:#1d57b8;--soft:#eef2f9}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0d1118;--card:#161b24;--ink:#e8ecf2;--mute:#97a2b2;--line:#273041;--accent:#16356e;--accent2:#3b6fd0;--soft:#1c2432}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans Thai",sans-serif}
.hero{background:linear-gradient(135deg,var(--accent),var(--accent2));color:#fff;padding:26px 16px 64px}
.wrap{max-width:860px;margin:0 auto;padding:0 16px}
.hero .wrap{padding:0}
header{display:flex;align-items:center;gap:16px}
header img{height:60px;width:auto;background:#fff;border-radius:12px;padding:6px}
h1{font-size:clamp(23px,4vw,34px);margin:0;line-height:1.15;letter-spacing:-.01em}
.sub{opacity:.88;margin-top:6px;font-size:14px}
.back{display:inline-block;margin-bottom:14px;color:#fff;text-decoration:none;font-weight:600;font-size:14px;opacity:.9}
.back:hover{text-decoration:underline}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin-top:14px}
.pills[hidden]{display:none}
.pills a{background:rgba(255,255,255,.16);color:#fff;text-decoration:none;border-radius:999px;padding:6px 14px;font-weight:600;font-size:14px;border:1px solid rgba(255,255,255,.35)}
.pills a[aria-current=true]{background:#fff;color:var(--accent)}
main{margin-top:-40px;padding-bottom:48px}
section{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:22px 24px;margin-bottom:16px;box-shadow:0 6px 24px rgba(10,25,60,.06)}
h2{margin:0 0 10px;font-size:20px;display:flex;align-items:center;gap:12px}
h2 b{display:inline-flex;width:30px;height:30px;border-radius:50%;background:var(--accent2);color:#fff;font-size:15px;align-items:center;justify-content:center;flex:none}
p{margin:8px 0}
ul{margin:8px 0;padding-left:22px}li{margin:4px 0}
.muted{color:var(--mute);font-size:14px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:10px}
.box{border:1px solid var(--line);border-radius:12px;padding:14px 16px;background:var(--soft)}
.box h3{margin:0 0 6px;font-size:15px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:12px 0}
.tile{text-align:center;border:1px solid var(--line);border-radius:12px;padding:14px 8px;background:var(--soft)}
.tile big{display:block;font-size:30px;font-weight:800;color:var(--accent2);line-height:1.1}
.tile span{font-size:13px;color:var(--mute)}
table{width:100%;border-collapse:collapse;margin:10px 0;font-size:14.5px}
th,td{padding:8px 10px;border-top:1px solid var(--line);text-align:left}
th{background:var(--soft);font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute)}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.btn{display:inline-block;background:var(--accent);color:#fff;text-decoration:none;font-weight:700;border-radius:999px;padding:10px 20px}
@media (max-width:640px){.cols{grid-template-columns:1fr}section{padding:18px 16px}}
</style>
</head>
<body>
<div class="hero"><div class="wrap">
  <a class="back" id="back" href="index.html">&larr; Back to the calculation</a>
  <header><img id="logo" alt="" hidden><div><h1>How the points are calculated</h1><div class="sub" id="sub"></div></div></header>
  <nav class="pills" id="pills" hidden></nav>
</div></div>
<main class="wrap" id="main"></main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
  var D=JSON.parse(document.getElementById('data').textContent), $=function(i){return document.getElementById(i)};
  if(D.logo){ $('logo').src=D.logo; $('logo').hidden=false; }
  function esc(t){ var d=document.createElement('div'); d.textContent=t; return d.innerHTML; }
  function sec(n,title,body){ return '<section><h2><b>'+n+'</b>'+title+'</h2>'+body+'</section>'; }
  function page(R){
    var E=R.explain||{days:365,nf:4,na:4,mode:'player',min:0}, pair=E.mode==='pair', h='';
    h+=sec(1,'Overview','<p>This page calculates points for the beach volleyball teams of the Asian Volleyball Confederation (AVC) federations, as of <b>'+esc(R.date)+'</b>, '
      +'using the same rules as the AVC Entry / Seeding points. Only players of AVC federations are included.</p>'
      +'<p><b>It is a reference tool, not an official ranking.</b> Its purpose is to help teams and federations check their points when entering AVC events such as the AVC Beach Tour. The official entry and seeding points are always those published by AVC.</p>');
    h+=sec(2,'Which results count','<p>Only events that <b>finished within the last '+E.days+' days</b> before the calculation date count. They fall on two sides:</p>'
      +'<div class="cols"><div class="box"><h3>FIVB side</h3><ul><li>FIVB Beach Pro Tour</li><li>World Championships</li><li>Olympic Games</li><li>National Tours</li><li>Multi-sport games hosted outside AVC</li></ul></div>'
      +'<div class="box"><h3>AVC side</h3><ul><li>AVC Continental Tour</li><li>Zonal events</li><li>AVC Championships</li><li>Under-age events</li><li>Multi-sport games hosted in an AVC country</li></ul></div></div>'
      +'<p class="muted">Events of other confederations, test events and snow volleyball are not counted.</p>');
    var caps='';
    if(E.champ!=null) caps+='<li>At most <b>'+E.champ+'</b> AVC Championship result counts.</li>';
    if(E.glob!=null) caps+='<li>At most <b>'+E.glob+'</b> Multi-sport or Zonal result counts in total (FIVB and AVC sides together).</li>';
    h+=sec(3,'How many results count','<p>Each side keeps only the player\'s best results:</p>'
      +'<div class="tiles"><div class="tile"><big>'+E.nf+'</big><span>best FIVB-side results</span></div><div class="tile"><big>'+E.na+'</big><span>best AVC-side results</span></div></div>'
      +(caps?'<p>Limits:</p><ul>'+caps+'</ul>':''));
    h+=sec(4,'Player points','<p>A player\'s points = points of the counted <b>FIVB-side</b> results + points of the counted <b>AVC-side</b> results, as earned in the FIVB VIS system. '
      +'The <b>Players</b> tabs show exactly this: one row per player, with his or her own points over the whole record, whoever the partner was.</p>');
    var exPair = '<p><b>By pair</b> - the team calculation counts <b>only the results the two players earned together</b>, like the FIVB team ranking. The same best-results rules and limits are applied to those results, and the team total is the points of both players added up. '
        +'A player who played with two partners appears in two teams, each with its own points.</p>'
        +'<p class="muted">Example (illustrative numbers): A and B earned 300 each at one event and 200 each at another. A also played an event with C and earned 400 each.</p>'
        +'<table><tr><th>Team</th><th class="n">Calculation</th><th class="n">Total</th></tr>'
        +'<tr><td>A / B</td><td class="n">(300 + 200) + (300 + 200)</td><td class="n"><b>1000</b></td></tr>'
        +'<tr><td>A / C</td><td class="n">400 + 400</td><td class="n"><b>800</b></td></tr></table>';
    var exPlayer = '<p><b>By players</b> - team total = <b>player 1 points + player 2 points</b>, where each player\'s points are his or her whole record, including results with other partners.</p>'
        +'<p class="muted">Example (illustrative numbers, same results as above): A has 300 + 200 + 400 = 900 points, B has 500 and C has 400. Team A / B = 900 + 500 = <b>1400</b>; team A / C = 900 + 400 = <b>1300</b>.</p>';
    var ex = E.both
      ? '<p>The page lets you <b>switch between two methods</b>; both use the same rules:</p>'+exPair+exPlayer
        +'<p class="muted">On the Players tabs, A has 900 points, B has 500 and C has 400 (each player\'s whole record).</p>'
      : (pair ? exPair : exPlayer);
    if(E.both) ex+='<p><b>Try a pair:</b> pick any two players to see how many points that pair would have under the method you selected, even if they have never played together (under "By pair" that is 0 until they play together).</p>';
    h+=sec(5,'Team points',ex);
    h+=sec(6,'Ties and updates','<ul><li>Teams with the same total share the same rank.</li>'
      +(E.min>1?'<li>Teams with fewer than '+E.min+' points are not listed.</li>':'')
      +'<li>The calculation is a snapshot as of the date shown; it is rebuilt from FIVB VIS data whenever a new version is published.</li>'
      +'<li>Click a team (or a player) in the list to see the exact results behind the points.</li>'
      +'<li>Under a player, <b>Full record</b> lists every result on file and says why each one counts or not: older than the period, a limit reached (e.g. only 1 Multi-sport / Zonal or 1 AVC Championship), not among the best results, or an event that is not counted.</li></ul>'
      +'<p style="margin-top:16px"><a class="btn" href="index.html#'+esc(R.id)+'">&larr; Back to the calculation</a></p>');
    return h;
  }
  function pick(id){
    var R=D.rankings.filter(function(r){return r.id===id;})[0]||D.rankings[D.rankings.length-1];
    if(!R){ $('main').innerHTML='<section>No rankings published yet.</section>'; return; }
    $('sub').textContent=D.title+' - '+R.name;
    $('back').href='index.html#'+R.id;
    $('main').innerHTML=page(R);
    var pills=$('pills'); pills.innerHTML=''; pills.hidden=D.rankings.length<2;
    D.rankings.forEach(function(r){ var a=document.createElement('a'); a.textContent=r.name; a.href='#'+r.id; a.setAttribute('aria-current', r.id===R.id); pills.appendChild(a); });
  }
  window.addEventListener('hashchange',function(){ pick(location.hash.slice(1)); window.scrollTo(0,0); });
  pick(location.hash.slice(1));
})();
</script>
</body>
</html>
"""


_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--bg:#f3f5f9;--card:#fff;--ink:#121722;--mute:#5b6676;--line:#e2e6ee;--accent:#0b2f6b;--accent2:#1d57b8;--accent-ink:#fff;--soft:#eef2f9;--gold:#d9a521;--silver:#9aa5b4;--bronze:#c27a43;--bar:#cfd9ee}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#0d1118;--card:#161b24;--ink:#e8ecf2;--mute:#97a2b2;--line:#273041;--accent:#16356e;--accent2:#3b6fd0;--accent-ink:#fff;--soft:#1c2432;--bar:#2a3a5c}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,"Noto Sans Thai",sans-serif}
.hero{background:linear-gradient(135deg,var(--accent),var(--accent2));color:var(--accent-ink);padding:26px 16px 70px}
.wrap{max-width:1040px;margin:0 auto;padding:0 16px}
.hero .wrap{padding:0}
header{display:flex;align-items:center;gap:16px}
header img{height:68px;width:auto;background:#fff;border-radius:12px;padding:6px}
h1{font-size:clamp(21px,3.6vw,31px);margin:0;line-height:1.15;letter-spacing:-.01em}
.sub{opacity:.85;margin-top:5px;font-size:14px}
main{margin-top:-52px;padding-bottom:48px}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 12px}
.pills[hidden]{display:none}
.pills a{background:var(--card);color:var(--accent2);text-decoration:none;border-radius:999px;padding:7px 16px;font-weight:600;font-size:14px;border:1px solid var(--line);box-shadow:0 2px 8px rgba(10,25,60,.08)}
.pills a[aria-current=true]{background:var(--accent);color:#fff;border-color:var(--accent)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:16px;box-shadow:0 6px 24px rgba(10,25,60,.08);overflow:hidden}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center;padding:14px}
.tabs{display:inline-flex;border:1px solid var(--line);border-radius:10px;overflow:hidden}
.tabs button{border:0;background:none;color:var(--ink);padding:9px 20px;font:inherit;font-weight:700;cursor:pointer}
.tabs button[aria-selected=true]{background:var(--accent);color:#fff}
tr.team .sm{font-size:12px;color:var(--mute);font-weight:400}
input,select{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:10px;padding:9px 12px;min-height:40px}
input{flex:1 1 200px;min-width:0}
.count{color:var(--mute);font-size:13px;margin-left:auto}
.zones{display:flex;flex-wrap:wrap;gap:8px;padding:0 14px 14px}
.zone{display:inline-flex;align-items:center;gap:7px;border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:999px;padding:5px 12px;font:inherit;font-size:13px;font-weight:600;cursor:pointer}
.zone i{width:10px;height:10px;border-radius:50%;background:var(--c)}
.zone[aria-pressed=true]{background:var(--c);border-color:var(--c);color:#fff}
.zone[aria-pressed=true] i{background:#fff}
table{width:100%;border-collapse:collapse}
th,td{padding:11px 12px;text-align:left;border-top:1px solid var(--line);vertical-align:middle}
th{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute);background:var(--soft)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
td.rk{width:58px}
.medal{display:inline-flex;width:30px;height:30px;border-radius:50%;align-items:center;justify-content:center;font-weight:800;color:#fff;font-size:14px}
.m1{background:var(--gold)}.m2{background:var(--silver)}.m3{background:var(--bronze)}
.rkn{font-weight:700;color:var(--mute);padding-left:9px}
tr.team{cursor:pointer}
tr.team td:first-child{box-shadow:inset 5px 0 0 var(--z,transparent)}
tr.team:hover td{background:var(--soft)}
tr.team:focus-visible{outline:2px solid var(--accent2);outline-offset:-2px}
.nfc{display:inline-flex;align-items:center;gap:8px;font-weight:700;font-size:13px}
.flag{width:28px;height:19px;border-radius:3px;box-shadow:0 0 0 1px rgba(0,0,0,.18);object-fit:cover;flex:none}
.names div{white-space:normal}
.names div{font-weight:600}
.tot{font-weight:800;font-size:17px}
tr.detail td{background:var(--soft);padding:16px}
.pl{margin-bottom:16px}.pl:last-child{margin-bottom:0}
.pl h3{margin:0 0 6px;font-size:15px;display:flex;align-items:center;gap:8px}
.pl h4{margin:10px 0 4px;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute)}
.res{width:100%;font-size:13px;background:var(--card);border:1px solid var(--line);border-radius:8px}
.res td,.res th{padding:6px 8px;background:none}
.res th{background:var(--soft)}
.res td:first-child{white-space:nowrap}
.none{color:var(--mute);font-size:13px}
.rec td.st{white-space:normal;min-width:150px}
.rec tr.nc td{color:var(--mute)}
.rec tr.ok td.st{color:#1c8a4a;font-weight:700}
details summary{cursor:pointer;font-weight:600;margin-top:8px}
.empty{padding:28px;text-align:center;color:var(--mute)}
.disc{margin-top:10px;font-size:13px;opacity:.92;max-width:720px;background:rgba(255,255,255,.14);border:1px solid rgba(255,255,255,.3);border-radius:10px;padding:7px 12px}
.howbtn{display:inline-block;margin-top:14px;background:#fff;color:var(--accent);font-weight:700;text-decoration:none;border-radius:999px;padding:9px 18px;font-size:14px;box-shadow:0 2px 10px rgba(0,0,0,.18)}
.howbtn:hover{filter:brightness(.95)}
.howbtn[hidden]{display:none}
.pairbox{padding:6px 16px 22px}
.pairbox h3{margin:6px 0 4px;font-size:18px}
.pairbox .hint{color:var(--mute);font-size:14px;margin:0 0 14px}
.pgrid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.pgrid label{display:block;font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute);margin-bottom:4px}
.pgrid input{width:100%}
.psw{display:inline-flex;border:1px solid var(--line);border-radius:10px;overflow:hidden;margin-bottom:12px}
.psw button{border:0;background:none;color:var(--ink);padding:7px 16px;font:inherit;font-weight:700;cursor:pointer}
.psw button[aria-pressed=true]{background:var(--accent);color:#fff}
.pres{margin-top:16px;border:1px solid var(--line);border-radius:14px;background:var(--soft);padding:16px}
.pcards{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.pcard{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px}
.pcard .nm{font-weight:700;display:flex;align-items:center;gap:8px}
.pcard .pt{font-size:22px;font-weight:800;margin-top:4px}
.pcard .sp{color:var(--mute);font-size:13px}
.ptot{text-align:center;margin:14px 0 4px}
.ptot big{display:block;font-size:40px;font-weight:800;color:var(--accent2);line-height:1.1}
.ptot span{color:var(--mute);font-size:14px}
.pnote{margin-top:10px;font-size:14px}
.pres details{margin-top:10px}.pres summary{cursor:pointer;font-weight:600}
.mbar{padding:0 14px 12px}
.mbar .lbl{font-size:12px;text-transform:uppercase;letter-spacing:.05em;color:var(--mute);margin-bottom:5px}
.mbar .psw{margin-bottom:6px}
.mbar .mdesc{color:var(--mute);font-size:13px}
.mbar[hidden]{display:none}
@media (max-width:720px){.pgrid,.pcards{grid-template-columns:1fr}}
.chip{display:inline-block;vertical-align:top;margin:2px 5px 2px 0;padding:4px 9px;border-radius:9px;font-size:12.5px;background:var(--soft);border:1px solid var(--line);border-left-width:4px}
.chip b{font-weight:800}.chip em{display:block;font-style:normal;color:var(--mute);font-size:11px}
.chip.A{border-left-color:#1d57b8}.chip.F{border-left-color:#c9162b}.chip.Z{border-left-color:#e0a100}
.nl{display:flex;gap:8px;align-items:flex-start;margin:2px 0}.nl>b{flex:none;width:40px;font-size:12px;color:var(--accent2);padding-top:7px}
.nl .cw{flex:1}.nl .lt{flex:none;font-weight:700;padding-top:6px;white-space:nowrap}
.qb{display:inline-block;background:#1c8a4a;color:#fff;border-radius:999px;padding:2px 9px;font-size:11px;font-weight:700}
.nfe{font-size:12px;color:var(--mute);font-weight:600}
.legend{display:flex;flex-wrap:wrap;gap:12px;margin-top:6px;font-size:12px;color:var(--mute)}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:4px;vertical-align:-1px}
footer{margin-top:18px;color:var(--mute);font-size:13px;text-align:center}
@media (max-width:720px){
  .hide-s{display:none}
  th,td{padding:10px 8px}
  .hero{padding-bottom:64px}
  header img{height:48px}
  .tabs{width:100%;overflow-x:auto}.tabs button{flex:1;white-space:nowrap;padding:9px 6px;font-size:12.5px}
}
</style>
</head>
<body>
<div class="hero"><div class="wrap">
  <header>
    <img id="logo" alt="" hidden>
    <div><h1 id="title"></h1><div class="sub" id="asof"></div></div>
  </header>
  <div class="disc">For reference when entering AVC events (e.g. AVC Beach Tour)</div>
  <a class="howbtn" id="how" href="how-it-works.html" hidden>How points are calculated &rarr;</a>
</div></div>
<main class="wrap">
  <nav class="pills" id="pills" aria-label="Rankings" hidden></nav>
  <div class="panel">
    <div class="bar">
      <div class="tabs" id="tabs" role="tablist" aria-label="Category"></div>
      <input id="q" type="search" placeholder="Search a player or country" aria-label="Search">
      <select id="nf" aria-label="Federation"><option value="">All federations</option></select>
      <span class="count" id="count"></span>
    </div>
    <div class="zones" id="zones" aria-label="Filter by zone"></div>
    <div class="mbar" id="mbar" hidden></div>
    <div class="pairbox" id="pairbox" hidden></div>
    <table id="tbl">
      <thead><tr id="thead"></tr></thead>
      <tbody id="body"></tbody>
    </table>
    <div class="empty" id="empty" hidden>No teams match.</div>
  </div>
  <footer><div id="foot"></div><div>For reference when entering AVC events (e.g. AVC Beach Tour)</div></footer>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(function(){
  var D = JSON.parse(document.getElementById('data').textContent), M = D.meta || {flag:{},zone:{},zones:[]};
  var R = null, cat = '', open = null, zoneSel = null, view = 'player';
  var $ = function(id){return document.getElementById(id)};
  var ZC = {}; M.zones.forEach(function(z){ ZC[z.name]=z.color; });
  $('title').textContent = D.title; $('foot').textContent = D.footer;
  if (D.logo){ $('logo').src = D.logo; $('logo').hidden = false; }
  function el(tag, cls, text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text!==undefined) e.textContent=text; return e; }
  function zoneColor(nf){ return ZC[M.zone[nf]] || ''; }
  function flag(nf){ if(!M.flag[nf]) return null; var i=el('img','flag'); i.src=M.flag[nf]; i.alt=''; i.loading='lazy'; return i; }
  function nfBadge(nf){ var s=el('span','nfc'), f=flag(nf); if(f) s.appendChild(f); s.appendChild(document.createTextNode(nf)); return s; }
  var PLAYERS = null;
  var MDESC = {pair:'By pair - only points the two earned together (like the FIVB team ranking)',
               player:"By players - each player's whole record, added together"};
  function teamsOf(g){ return (view!==R.mode && R.teams_alt && R.teams_alt[view]) ? R.teams_alt[view][g] : R.teams[g]; }
  function methodBar(){
    var mb=$('mbar'); mb.innerHTML='';
    var show=!!R.teams_alt && !isPl(cat); mb.hidden=!show; if(!show) return;
    mb.appendChild(el('div','lbl','Calculation method'));
    var sw=el('div','psw');
    [['pair','By pair'],['player','By players']].forEach(function(m){
      var b=el('button','',m[1]); b.setAttribute('aria-pressed', view===m[0]);
      b.onclick=function(){ if(view===m[0]) return; view=m[0]; open=null; zoneSel=null; setCat(cat); };
      sw.appendChild(b);
    });
    mb.appendChild(sw); mb.appendChild(el('div','mdesc',MDESC[view]));
  }
  /* ---- the scoring rules, run in the page (same best-N / cap rules as the app) ---- */
  function selBest(list,cfg){
    var s=list.slice().sort(function(a,b){return b.p-a.p;}), grp={}, used={}, out=[];
    cfg.shared.forEach(function(g){ var k=g.slice().sort().join('|'); g.forEach(function(b){ grp[b]=k; }); });
    for(var i=0;i<s.length;i++){
      var o=s[i]; if(out.length>=cfg.max) break;
      var k=grp[o.b]||o.b, lim=cfg.caps[o.b]; if(lim==null && cfg.caps[k]!=null) lim=cfg.caps[k];
      if(lim!=null && (used[k]||0)>=lim){ o.why='cap'; o.lim=lim; continue; }
      out.push(o); used[k]=(used[k]||0)+1;
    }
    return out;
  }
  function scoreRes(list){
    var S=R.sim, T=S.tmpl, F=[], A=[], all=[];
    list.forEach(function(x){ var e=S.ev[x[0]], o={ei:x[0],p:x[1],r:x[2],m:x[3],b:e[4],side:e[3],why:'',src:x,sel:false}; all.push(o); (e[3]==='F'?F:A).push(o); });
    T.glob.forEach(function(g){
      var bs={}; g.buckets.forEach(function(b){ bs[b]=1; });
      var tg=F.filter(function(o){return bs[o.b];}).concat(A.filter(function(o){return bs[o.b];}));
      if(tg.length<=g.limit) return;
      tg.sort(function(a,b){return b.p-a.p;});
      var keep=tg.slice(0,g.limit);
      tg.forEach(function(o){ if(keep.indexOf(o)<0){ o.why='glob'; o.lim=g.limit; } });
      F=F.filter(function(o){return !bs[o.b]||keep.indexOf(o)>=0;}); A=A.filter(function(o){return !bs[o.b]||keep.indexOf(o)>=0;});
    });
    var f=selBest(F,T.F), a=selBest(A,T.A), sum=function(l){return l.reduce(function(t,o){return t+o.p;},0);};
    f.concat(a).forEach(function(o){ o.sel=true; });
    all.forEach(function(o){ if(!o.sel && !o.why){ o.why='best'; o.lim=(o.side==='F'?T.F:T.A).max; } });
    return {F:f,A:a,ft:sum(f),at:sum(a),t:sum(f)+sum(a),all:all};
  }
  function simScore(A,B,mode){
    var ok=function(x){return x[4]===0;};
    if(mode==='pair') return [scoreRes(A.r.filter(function(x){return ok(x)&&x[3]===B.no;})), scoreRes(B.r.filter(function(x){return ok(x)&&x[3]===A.no;}))];
    return [scoreRes(A.r.filter(ok)), scoreRes(B.r.filter(ok))];
  }
  var BN={championship:'AVC Championship',multisport:'Multi-sport',zonal:'Zonal'};
  function fullRecord(p,mode,partner){
    /* every result of the player, newest first, with the reason why it counts or not */
    var S=R.sim, E=R.explain||{days:365}, elig=[], idx=[];
    p.r.forEach(function(x,i){ if(x[4]===0 && (mode!=='pair'||x[3]===partner)){ elig.push(x); idx.push(i); } });
    var sc=scoreRes(elig), byRes=new Map();
    sc.all.forEach(function(o){ byRes.set(o.src,o); });
    var rows=p.r.map(function(x){
      var e=S.ev[x[0]], st, ok=false, o=byRes.get(x);
      if(x[4]===1) st='Older than '+E.days+' days before the calculation date';
      else if(x[4]===5) st='After the calculation date';
      else if(x[4]===2) st='Not counted: '+(e[4]==='test_or_snow'?'test / snow volleyball event':'event of another confederation');
      else if(x[4]===3) st='Not counted: event type not recognised';
      else if(!o) st='Played with another partner (not used in the pair method)';
      else if(o.sel){ ok=true; st='Counted - '+(o.side==='F'?'FIVB':'AVC')+' side'; }
      else if(o.why==='glob') st='Limit reached: only '+o.lim+' Multi-sport / Zonal result counts in total (FIVB + AVC sides)';
      else if(o.why==='cap') st='Limit reached: only '+o.lim+' '+(BN[o.b]||o.b)+' result'+(o.lim>1?'s':'')+' counts';
      else st='Not among the best '+o.lim+' '+(o.side==='F'?'FIVB':'AVC')+'-side results (higher-scoring results already counted)';
      return {iso:e[5],d:e[1],t:e[0],k:e[2],m:S.nm[x[3]]||'',r:x[2],p:x[1],st:st,ok:ok};
    });
    rows.sort(function(a,b){ return a.iso<b.iso?1:a.iso>b.iso?-1:0; });
    return rows;
  }
  function recordBox(rows){
    var d=document.createElement('details'), sm=document.createElement('summary'), n=rows.filter(function(r){return r.ok;}).length;
    sm.textContent='Full record - all '+rows.length+' results ('+n+' counted)'; d.appendChild(sm);
    if(!rows.length){ d.appendChild(el('div','none','No results on record.')); return d; }
    var t=el('table','res rec'), h=el('tr');
    ['Date','Tournament','Type','Partner','Rank','Pts','Status'].forEach(function(x,i){ var c=el('th','',x); if(i==2||i==3) c.className='hide-s'; if(i==4||i==5) c.className='num'; h.appendChild(c); });
    t.appendChild(h);
    rows.forEach(function(r){
      var tr=el('tr',r.ok?'ok':'nc');
      tr.appendChild(el('td','',r.d)); tr.appendChild(el('td','',r.t)); tr.appendChild(el('td','hide-s',r.k)); tr.appendChild(el('td','hide-s',r.m));
      tr.appendChild(el('td','num',r.r==null?'':String(r.r))); tr.appendChild(el('td','num',String(r.p))); tr.appendChild(el('td','st',r.st));
      t.appendChild(tr);
    });
    d.appendChild(t); return d;
  }
  function rowOf(o){ var e=R.sim.ev[o.ei]; return {d:e[1],t:e[0],k:e[2],m:R.sim.nm[o.m]||'',r:o.r,p:o.p}; }
  window.__check=function(){   /* self-test: the page's own scoring must match every listed team */
    var bad=[], byNo={}; R.sim.pl.forEach(function(p){ byNo[p.no]=p; });
    ['pair','player'].forEach(function(m){
      var T=(m===R.mode)?R.teams:(R.teams_alt&&R.teams_alt[m]); if(!T) return;
      Object.keys(T).forEach(function(g){ T[g].forEach(function(t){
        var A=byNo[t.p[0].no], B=byNo[t.p[1].no]; if(!A||!B){ bad.push([m,g,'missing',t.p[0].n]); return; }
        var r=simScore(A,B,m), tot=r[0].t+r[1].t;
        if(tot!==t.total) bad.push([m,g,t.p[0].n,t.p[1].n,t.total,tot]);
      }); });
    });
    if(R.players) Object.keys(R.players).forEach(function(g){ R.players[g].forEach(function(q){
      var sp=byNo[q.no]; if(!sp){ bad.push(['player',g,'missing',q.n]); return; }
      var rows=fullRecord(sp,'player'), sum=rows.reduce(function(t,r){return t+(r.ok?r.p:0);},0);
      if(sum!==q.fivb+q.avc) bad.push(['player',g,q.n,q.fivb+q.avc,sum]);
    }); });
    return bad;
  };
  var PAIR='Try a pair', pg={g:null,a:'',b:''};
  function isPair(c){ return c===PAIR; }
  function findPl(list,txt){
    txt=(txt||'').trim().toLowerCase(); if(!txt) return null;
    var hit=list.filter(function(p){ return (p.n+' ('+p.nf+')').toLowerCase()===txt; });
    if(hit.length) return hit[0];
    hit=list.filter(function(p){ return p.n.toLowerCase()===txt; });
    return hit.length===1?hit[0]:null;
  }
  function plCard(p){
    var c=el('div','pcard'), n=el('div','nm'), f=flag(p.nf); if(f) n.appendChild(f);
    n.appendChild(document.createTextNode(p.n+' ('+p.nf+')')); c.appendChild(n);
    c.appendChild(el('div','pt',p.best+' pts'));
    c.appendChild(el('div','sp','FIVB '+p.fivb+' + AVC '+p.avc)); return c;
  }
  function renderPair(){
    var box=$('pairbox'), G=R.categories; if(!pg.g||G.indexOf(pg.g)<0){ pg.g=G[0]; pg.a=''; pg.b=''; }
    var S=R.sim, list=S ? S.pl.filter(function(p){return p.in && p.g===pg.g && p.r.length;}).sort(function(a,b){return a.n.localeCompare(b.n);})
                        : buildPlayers(pg.g+' players');
    box.innerHTML='';
    box.appendChild(el('h3','','Try your own pair'));
    box.appendChild(el('p','hint','Pick any two players to see the points of that pair as of '+R.date+', even if they have never played together.'));
    var sw=el('div','psw'); G.forEach(function(g){ var b=el('button','',g); b.setAttribute('aria-pressed',g===pg.g); b.onclick=function(){ pg.g=g; pg.a=''; pg.b=''; renderPair(); }; sw.appendChild(b); });
    box.appendChild(sw);
    var dl=document.createElement('datalist'); dl.id='pllist';
    list.forEach(function(p){ var o=document.createElement('option'); o.value=p.n+' ('+p.nf+')'; dl.appendChild(o); });
    box.appendChild(dl);
    var grid=el('div','pgrid'), res=el('div','pres'); res.hidden=true;
    function field(lbl,key){
      var w=el('div'), l=el('label','',lbl), i=document.createElement('input');
      i.setAttribute('list','pllist'); i.placeholder='Type a name'; i.value=pg[key]; i.autocomplete='off';
      i.addEventListener('input',function(){ pg[key]=i.value; show(); });
      w.appendChild(l); w.appendChild(i); return w;
    }
    grid.appendChild(field('Player A','a')); grid.appendChild(field('Player B','b'));
    box.appendChild(grid); box.appendChild(res);
    function card(p,sc){
      var c=el('div','pcard'), n=el('div','nm'), f=flag(p.nf); if(f) n.appendChild(f);
      n.appendChild(document.createTextNode(p.n+' ('+p.nf+')')); c.appendChild(n);
      c.appendChild(el('div','pt',sc.t+' pts')); c.appendChild(el('div','sp','FIVB '+sc.ft+' + AVC '+sc.at)); return c;
    }
    function show(){
      var A=findPl(list,pg.a), B=findPl(list,pg.b); res.innerHTML='';
      if(!A||!B){ res.hidden=!(pg.a||pg.b); if(res.hidden) return;
        res.appendChild(el('div','none', (pg.a&&!A?'Player A not found. ':'')+(pg.b&&!B?'Player B not found. ':'')+'Choose a name from the list (players without points in the period are not listed).')); return; }
      res.hidden=false;
      if(A===B){ res.appendChild(el('div','none','Choose two different players.')); return; }
      var sa, sb, tot, note=[];
      if(S){
        var r=simScore(A,B,view); sa=r[0]; sb=r[1]; tot=sa.t+sb.t;
      } else {
        sa={t:A.best,ft:A.fivb,at:A.avc,F:null,A:null,old:A}; sb={t:B.best,ft:B.fivb,at:B.avc,F:null,A:null,old:B}; tot=A.best+B.best;
      }
      var cards=el('div','pcards'); cards.appendChild(card(A,sa)); cards.appendChild(card(B,sb)); res.appendChild(cards);
      var t=el('div','ptot'); t.appendChild(el('big','',String(tot)));
      t.appendChild(el('span','','points as a pair  (FIVB '+(sa.ft+sb.ft)+' + AVC '+(sa.at+sb.at)+')')); res.appendChild(t);
      var teams=teamsOf(pg.g)||[];
      var ex=teams.filter(function(x){ var a=x.p[0].n,b=x.p[1].n; return (a===A.n&&b===B.n)||(a===B.n&&b===A.n); })[0];
      if(ex) note.push('In the list: #'+ex.rank+' with '+ex.total+' pts.');
      else note.push('This pair is not in the list.');
      var above=teams.filter(function(x){return x.total>tot;}).length;
      if(tot>0) note.push('With '+tot+' pts it would sit at about #'+(above+1)+' of '+teams.length+' teams ('+(view==='pair'?'by pair':'by players')+').');
      if(S && view==='pair'){
        note.push(tot>0 ? 'Method: only the results these two players earned together count.'
                       : 'These two have no result together in the period, so as a pair they have 0 points. Switch the method to "By players" to add up each player\'s whole record.');
      } else note.push("Method: each player's points over the whole period, added up - the same way Entry / Seeding points are worked out for a new pairing.");
      note.forEach(function(x){ res.appendChild(el('div','pnote',x)); });
      [[A,sa],[B,sb]].forEach(function(x){
        var p=x[0], sc=x[1];
        var d=document.createElement('details'), sm=document.createElement('summary'); sm.textContent=p.n+' - counted results'; d.appendChild(sm);
        var fr=sc.old?sc.old.fr:sc.F.map(rowOf), ar=sc.old?sc.old.ar:sc.A.map(rowOf);
        d.appendChild(el('h4','','FIVB side - '+sc.ft+' pts')); d.appendChild(resultsTable(fr));
        d.appendChild(el('h4','','AVC side - '+sc.at+' pts')); d.appendChild(resultsTable(ar));
        if(S) d.appendChild(recordBox(fullRecord(p,view,p===A?B.no:A.no)));
        res.appendChild(d);
      });
    }
    show();
  }
  function isPl(c){ return c.indexOf(' players')>0; }
  function buildPlayers(c){
    var g=c.split(' ')[0], list;
    if(R.players && R.players[g]) list=R.players[g].map(function(p){ return {no:p.no,n:p.n,nf:p.nf,fivb:p.fivb,avc:p.avc,fr:p.fr,ar:p.ar,best:p.fivb+p.avc}; });
    else { var map={};   // older files: best entry found in the pairs
      (R.teams[g]||[]).forEach(function(t){ t.p.forEach(function(p){ var k=p.n+'|'+p.nf, pts=p.fivb+p.avc;
        if(!map[k]||pts>map[k].best) map[k]={n:p.n,nf:p.nf,fivb:p.fivb,avc:p.avc,fr:p.fr,ar:p.ar,best:pts}; }); });
      list=Object.keys(map).map(function(k){return map[k];}); }
    list.sort(function(a,b){return b.best-a.best||a.n.localeCompare(b.n);});
    var prev=null,rank=0; list.forEach(function(e,i){ if(e.best!==prev){rank=i+1;prev=e.best;} e.rank=rank; });
    return list;
  }
  function plist(){ if(!PLAYERS) PLAYERS={}; return PLAYERS[cat] || (PLAYERS[cat]=buildPlayers(cat)); }
  function setHead(cols){
    var h=$('thead'); h.innerHTML='';
    cols.forEach(function(c){ var th=el('th',c[1]||'',c[0]); h.appendChild(th); });
  }
  function playerDetail(e){
    var tr=el('tr','detail'), td=el('td'); td.colSpan=6; var box=el('div','pl');
    box.appendChild(el('h4','','FIVB side - '+e.fivb+' pts')); box.appendChild(resultsTable(e.fr));
    box.appendChild(el('h4','','AVC side - '+e.avc+' pts')); box.appendChild(resultsTable(e.ar));
    var sp=R.sim && R.sim.pl.filter(function(x){return x.no===e.no;})[0];
    if(sp) box.appendChild(recordBox(fullRecord(sp,'player')));
    td.appendChild(box); tr.appendChild(td); return tr;
  }
  function renderPlayers(){
    var q=$('q').value.trim().toLowerCase(), nf=$('nf').value, body=$('body'), P=plist();
    body.innerHTML='';
    setHead([['#'],['NF'],['Player'],['FIVB','num hide-s'],['AVC','num hide-s'],['Points','num']]);
    var list=P.filter(function(e){
      if(zoneSel && M.zone[e.nf]!==zoneSel) return false;
      if(nf && e.nf!==nf) return false;
      return !q || (e.n+' '+e.nf).toLowerCase().indexOf(q)>=0;
    });
    list.forEach(function(e){
      var key='P'+cat+e.n+e.nf, z=zoneColor(e.nf);
      var tr=el('tr','team'); tr.tabIndex=0; if(z) tr.style.setProperty('--z',z);
      var rk=el('td','rk'); rk.appendChild(e.rank<=3?el('span','medal m'+e.rank,String(e.rank)):el('span','rkn',String(e.rank))); tr.appendChild(rk);
      var c=el('td'); c.appendChild(nfBadge(e.nf)); tr.appendChild(c);
      tr.appendChild(el('td','names')).appendChild(el('div','',e.n));
      tr.appendChild(el('td','num hide-s',String(e.fivb))); tr.appendChild(el('td','num hide-s',String(e.avc)));
      var tot=el('td','num'); tot.appendChild(el('div','tot',String(e.best))); tr.appendChild(tot);
      var toggle=function(){ open=(open===key)?null:key; render(); };
      tr.addEventListener('click',toggle);
      tr.addEventListener('keydown',function(ev){ if(ev.key==='Enter'||ev.key===' '){ev.preventDefault();toggle();} });
      body.appendChild(tr); if(open===key) body.appendChild(playerDetail(e));
    });
    $('empty').hidden=list.length>0;
    $('count').textContent=list.length+' of '+P.length+' players';
  }
  function fillFilters(){
    if(isPair(cat)) return;
    var s=$('nf'), keep=s.value, set={}, zs={};
    if(isPl(cat)){ plist().forEach(function(e){ set[e.nf]=1; zs[M.zone[e.nf]]=(zs[M.zone[e.nf]]||0)+1; }); }
    else teamsOf(cat).forEach(function(t){ set[t.nf]=1; zs[M.zone[t.nf]]=(zs[M.zone[t.nf]]||0)+1; t.p.forEach(function(p){ set[p.nf]=1; }); });
    s.innerHTML=''; s.appendChild(new Option('All federations',''));
    Object.keys(set).sort().forEach(function(n){ s.appendChild(new Option(n,n)); });
    s.value = set[keep] ? keep : '';
    var zb=$('zones'); zb.innerHTML='';
    M.zones.forEach(function(z){
      if(!zs[z.name]) return;
      var b=el('button','zone'); b.style.setProperty('--c',z.color); b.setAttribute('aria-pressed', zoneSel===z.name);
      b.appendChild(el('i')); b.appendChild(document.createTextNode(z.name + ' (' + zs[z.name] + ')'));
      b.onclick=function(){ zoneSel = (zoneSel===z.name)?null:z.name; open=null; fillFilters(); render(); };
      zb.appendChild(b);
    });
    zb.hidden = !zb.children.length;
  }
  function resultsTable(list, noMate){
    if(!list.length) return el('div','none','No counted results.');
    var t=el('table','res'), h=el('tr');
    ['Date','Tournament','Type','Teammate','Rank','Pts'].forEach(function(x,i){ if(noMate&&i==3) return; var c=el('th','',x); if(i==2||i==3) c.className='hide-s'; if(i>=4) c.className='num'; h.appendChild(c); });
    t.appendChild(h);
    list.forEach(function(r){
      var tr=el('tr');
      tr.appendChild(el('td','',r.d)); tr.appendChild(el('td','',r.t));
      tr.appendChild(el('td','hide-s',r.k)); if(!noMate) tr.appendChild(el('td','hide-s',r.m||''));
      tr.appendChild(el('td','num',r.r==null?'':String(r.r))); tr.appendChild(el('td','num',String(r.p)));
      t.appendChild(tr);
    });
    return t;
  }
  function merge(a,b){
    var m={}, out=[];
    (a||[]).concat(b||[]).forEach(function(r){ var k=r.d+'|'+r.t+'|'+r.k; if(m[k]){ m[k].p+=r.p; } else { m[k]={d:r.d,t:r.t,k:r.k,r:r.r,p:r.p}; out.push(m[k]); } });
    out.sort(function(x,y){ return y.p-x.p; });
    return out;
  }
  function pairDetail(team){
    var tr=el('tr','detail'), td=el('td'); td.colSpan=6; var a=team.p[0], b=team.p[1];
    var box=el('div','pl'), h=el('h3');
    h.appendChild(document.createTextNode(a.n+' / '+b.n+' - '+team.total+' pts together')); box.appendChild(h);
    box.appendChild(el('h4','','FIVB side - '+(a.fivb+b.fivb)+' pts')); box.appendChild(resultsTable(merge(a.fr,b.fr),true));
    box.appendChild(el('h4','','AVC side - '+(a.avc+b.avc)+' pts')); box.appendChild(resultsTable(merge(a.ar,b.ar),true));
    td.appendChild(box);
    if(team.events){ td.appendChild(el('div','none','Played together in ' + team.events + ' event' + (team.events>1?'s':'') + (team.last?' (latest ' + team.last + ')':'') + '.')); }
    tr.appendChild(td); return tr;
  }
  function detail(team){
    if(view==='pair') return pairDetail(team);
    var tr=el('tr','detail'), td=el('td'); td.colSpan=6;
    team.p.forEach(function(p){
      var box=el('div','pl'), h=el('h3'); var f=flag(p.nf); if(f) h.appendChild(f);
      h.appendChild(document.createTextNode(p.n + ' (' + p.nf + ') - ' + (p.fivb+p.avc) + ' pts')); box.appendChild(h);
      box.appendChild(el('h4','','FIVB side - ' + p.fivb + ' pts')); box.appendChild(resultsTable(p.fr));
      box.appendChild(el('h4','','AVC side - ' + p.avc + ' pts')); box.appendChild(resultsTable(p.ar));
      td.appendChild(box);
    });
    if(team.events){ td.appendChild(el('div','none','Played together in ' + team.events + ' event' + (team.events>1?'s':'') + (team.last?' (latest ' + team.last + ')':'') + '.')); }
    tr.appendChild(td); return tr;
  }
  function render(){
    if(isPair(cat)) return;
    if(isPl(cat)) return renderPlayers();
    setHead([['#'],['NF'],['Team'],['FIVB','num hide-s'],['AVC','num hide-s'],['Total','num']]);
    var q=$('q').value.trim().toLowerCase(), nf=$('nf').value, body=$('body');
    var all=teamsOf(cat), max=all.length?all[0].total:1; body.innerHTML='';
    var list=all.filter(function(t){
      if(zoneSel && M.zone[t.nf]!==zoneSel) return false;
      if(nf && t.nf!==nf && t.p[0].nf!==nf && t.p[1].nf!==nf) return false;
      if(!q) return true;
      return (t.nf+' '+t.p[0].n+' '+t.p[1].n).toLowerCase().indexOf(q)>=0;
    });
    list.forEach(function(t,i){
      var key=cat+i+t.p[0].n+t.p[1].n, z=zoneColor(t.nf);
      var tr=el('tr','team'); tr.tabIndex=0; tr.setAttribute('aria-expanded', open===key); if(z) tr.style.setProperty('--z',z);
      var rk=el('td','rk');
      rk.appendChild(t.rank<=3 ? el('span','medal m'+t.rank,String(t.rank)) : el('span','rkn',String(t.rank)));
      tr.appendChild(rk);
      var c=el('td'); c.appendChild(nfBadge(t.nf)); tr.appendChild(c);
      var n=el('td','names'); n.appendChild(el('div','p1',t.p[0].n)); n.appendChild(el('div','',t.p[1].n)); tr.appendChild(n);
      var f=el('td','num hide-s'); if(view==='pair'){ f.appendChild(el('div','',String(t.p[0].fivb+t.p[1].fivb))); } else { f.appendChild(el('div','',String(t.p[0].fivb))); f.appendChild(el('div','',String(t.p[1].fivb))); } tr.appendChild(f);
      var a=el('td','num hide-s'); if(view==='pair'){ a.appendChild(el('div','',String(t.p[0].avc+t.p[1].avc))); } else { a.appendChild(el('div','',String(t.p[0].avc))); a.appendChild(el('div','',String(t.p[1].avc))); } tr.appendChild(a);
      var tot=el('td','num'); tot.appendChild(el('div','tot',String(t.total)));
      tr.appendChild(tot);
      var toggle=function(){ open=(open===key)?null:key; render(); };
      tr.addEventListener('click', toggle);
      tr.addEventListener('keydown', function(e){ if(e.key==='Enter'||e.key===' '){ e.preventDefault(); toggle(); } });
      body.appendChild(tr);
      if(open===key) body.appendChild(detail(t));
    });
    $('empty').hidden=list.length>0;
    $('count').textContent=list.length+' of '+all.length+' teams';
  }
  /* ---- National Federation rankings (kind 'nf') ---- */
  var TYC={AVC:'A',FIVB:'F',Zonal:'Z'};
  function chip(x){ var c=el('span','chip '+(TYC[x.y]||'A')); c.appendChild(el('b','',String(x.p))); c.appendChild(document.createTextNode(' '+x.e)); c.appendChild(el('em','',x.t)); return c; }
  function nfBar(){
    var mb=$('mbar'); mb.hidden=false; mb.innerHTML='';
    mb.appendChild(el('div','lbl','How this ranking is calculated'));
    mb.appendChild(el('div','mdesc',R.rule||''));
    var lg=el('div','legend'); [['#1d57b8','AVC tournament'],['#c9162b','FIVB tournament'],['#e0a100','Multi-sport / Zonal']].forEach(function(x){
      var s=el('span'); var i=el('i'); i.style.background=x[0]; s.appendChild(i); s.appendChild(document.createTextNode(x[1])); lg.appendChild(s); });
    lg.appendChild(el('span','','Period '+R.period+' · tap a row to see results that were not counted'));
    mb.appendChild(lg);
  }
  function nfDetail(r){
    var tr=el('tr','detail'), td=el('td'); td.colSpan=5; var box=el('div','pl'), any=false;
    r.lines.forEach(function(ln){
      if(!ln.other.length) return; any=true;
      box.appendChild(el('h4','',(r.lines.length>1?ln.label+' - ':'')+'results not counted'));
      var t=el('table','res'), h=el('tr'); ['Event','Date','Team','Pts','Why not counted'].forEach(function(x){ h.appendChild(el('th',x==='Pts'?'num':'',x)); }); t.appendChild(h);
      ln.other.forEach(function(x){ var q=el('tr'); q.appendChild(el('td','',x.e)); q.appendChild(el('td','',x.d)); q.appendChild(el('td','',x.t));
        q.appendChild(el('td','num',String(x.p))); q.appendChild(el('td','',x.why)); t.appendChild(q); });
      box.appendChild(t);
    });
    if(!any) box.appendChild(el('div','none','Every result of this entry is counted.'));
    if(r.lots) box.appendChild(el('div','none','Tied on every tie-break: decided by a drawing of lots.'));
    td.appendChild(box); tr.appendChild(td); return tr;
  }
  function renderNF(){
    var wch=R.nfmode==='wch';
    setHead([['#'],['NF'],['Counted results'+(wch?' (best 6)':' (best 4 events per line)')],['Points','num'],['']]);
    var q=$('q').value.trim().toLowerCase(), body=$('body'); body.innerHTML='';
    var all=R.nfrows[cat]||[];
    var list=all.filter(function(r){ if(!q) return true;
      var t=r.nf+' '+r.entry; r.lines.forEach(function(l){ l.counted.concat(l.other).forEach(function(x){ t+=' '+x.t+' '+x.e; }); });
      return t.toLowerCase().indexOf(q)>=0; });
    list.forEach(function(r,i){
      var key=cat+i+r.nf+r.entry, z=zoneColor(r.nf);
      var tr=el('tr','team'); tr.tabIndex=0; tr.setAttribute('aria-expanded', open===key); if(z) tr.style.setProperty('--z',z);
      var rk=el('td','rk'); rk.appendChild(r.rank<=3 ? el('span','medal m'+r.rank,String(r.rank)) : el('span','rkn',String(r.rank))); tr.appendChild(rk);
      var c=el('td'); c.appendChild(nfBadge(r.nf)); if(r.entry) c.appendChild(el('div','nfe',r.entry)); tr.appendChild(c);
      var cw=el('td');
      r.lines.forEach(function(ln){ var row=el('div','nl'); if(r.lines.length>1) row.appendChild(el('b','',ln.label));
        var w=el('div','cw'); ln.counted.forEach(function(x){ w.appendChild(chip(x)); }); row.appendChild(w);
        if(r.lines.length>1) row.appendChild(el('div','lt',String(ln.total))); cw.appendChild(row); });
      tr.appendChild(cw);
      var tot=el('td','num'); tot.appendChild(el('div','tot',String(r.total))); tr.appendChild(tot);
      var st=el('td'); if(r.q) st.appendChild(el('span','qb','Qualified')); tr.appendChild(st);
      var toggle=function(){ open=(open===key)?null:key; renderNF(); };
      tr.addEventListener('click', toggle);
      tr.addEventListener('keydown', function(e){ if(e.key==='Enter'||e.key===' '){ e.preventDefault(); toggle(); } });
      body.appendChild(tr); if(open===key) body.appendChild(nfDetail(r));
    });
    $('empty').hidden=list.length>0; $('empty').textContent='No entries match.';
    $('count').textContent=list.length+' of '+all.length+' entries';
  }
  function setCatNF(c){
    cat=c; open=null;
    var tabs=$('tabs'); tabs.innerHTML='';
    R.categories.forEach(function(x){ var b=el('button','',x); b.setAttribute('role','tab'); b.setAttribute('aria-selected', x===c); b.onclick=function(){ setCatNF(x); }; tabs.appendChild(b); });
    ['nf','zones'].forEach(function(i){ $(i).style.display='none'; });
    ['q','count','tbl','empty'].forEach(function(i){ $(i).style.display=''; });
    $('q').placeholder='Search a country or team'; $('pairbox').hidden=true;
    nfBar(); renderNF();
  }
  function setCat(c){
    $('q').placeholder='Search a player or country';
    cat=c; open=null; zoneSel=null;
    var tabs=$('tabs'); tabs.innerHTML='';
    R.categories.concat(R.categories.map(function(g){return g+' players';})).concat([PAIR]).forEach(function(x){
      var b=el('button','',x); b.setAttribute('role','tab'); b.setAttribute('aria-selected', x===c);
      b.onclick=function(){ setCat(x); }; tabs.appendChild(b);
    });
    var pr=isPair(c);
    ['q','nf','count','zones','tbl','empty'].forEach(function(i){ var e=$(i); if(e) e.style.display=pr?'none':''; });
    $('pairbox').hidden=!pr;
    methodBar();
    if(pr){ renderPair(); return; }
    fillFilters(); render();
  }
  function pick(id){
    R=D.rankings.filter(function(r){return r.id===id;})[0] || D.rankings[D.rankings.length-1];
    $('asof').textContent=R.name+' - as of '+R.date+(R.description?' · '+R.description:'');
    var pills=$('pills'); pills.innerHTML=''; pills.hidden=D.rankings.length<2;
    D.rankings.forEach(function(r){ var a=el('a','',r.name); a.href='#'+r.id; a.setAttribute('aria-current', r.id===R.id); pills.appendChild(a); });
    var hb=$('how'); hb.hidden=!R.explain; hb.href='how-it-works.html#'+R.id;
    view='player'; PLAYERS=null; $('q').value='';
    if(R.kind==='nf'){ setCatNF(R.categories[0]); return; }
    setCat(R.categories[0]);
  }
  window.addEventListener('hashchange', function(){ pick(location.hash.slice(1)); });
  $('q').addEventListener('input', render); $('nf').addEventListener('change', render);
  if(!D.rankings.length){ $('asof').textContent='No rankings published yet.'; return; }
  pick(location.hash.slice(1));
})();
</script>
</body>
</html>
"""
