"""
nf_ranking.py
-------------
National Federation (NF) rankings: points of a FEDERATION, not of a pair.

Worked out like the "Federation Points" sheet of the Asian U18 entry list:
  * every AVC tournament that finished inside the window counts as one "event";
  * in each event an NF has up to 2 lines: its best finished team (NF 1) and its
    second best finished team (NF 2). The points of a team are the points of both players;
  * each line keeps its own best N events (ties: the later event), subject to the caps;
  * NF points = NF 1 total + NF 2 total.

Two presets are defined (parameters can be edited on the page):
  1) National Federation Rankings for Asian Underage Championships
     - best 4 events of AVC tournaments, only 1 Asian Sr Championships counted.
  2) National Federation Rankings for World Championships
     - best 6 results (AVC + FIVB), at most 3 from FIVB events; a better AVC result can
       replace a FIVB one. (Rules taken from the 2027 pathway draft - see the notes on the page.)
"""

from datetime import date, timedelta
from typing import Dict, List, Optional

from classification import classify_tournament

PRESET_U = "National Federation Rankings for Asian Underage Championships"
PRESET_W = "National Federation Rankings for World Championships"

PRESETS: Dict[str, dict] = {
    PRESET_U: {
        "name": PRESET_U,
        "lookback_days": 365,
        "lines": 2,                       # best finished team + second best finished team of the NF
        "sides": ["AVC"],                 # AVC tournaments only
        "fivb_buckets": [],
        "max_events": 4,                  # events kept per line
        "max_fivb": 0,
        "caps": {"championship": 1},      # only 1 Asian Sr Championships
        "ref_label": "General Technical Meeting date",
        "rule_text": ("The federation points are calculated from the sum of the 2 best finished teams of the NF "
                      "from each AVC tournament in the last 365 days (maximum 4 events in total, and only 1 "
                      "Asian Sr Championships will be counted)."),
    },
    PRESET_W: {
        "name": PRESET_W,
        "lookback_days": 365,
        "lines": 2,
        "sides": ["AVC", "FIVB"],
        "avc_buckets": ["continental_tour", "championship", "zonal", "multisport"],
        "fivb_buckets": ["pro_tour", "multisport"],
        "mode": "wch",
        "quota": 4,
        "max_events": 6,
        "max_fivb": 3,
        "caps": {},
        "ref_label": "Ranking date (cut-off)",
        "rule_text": ("AVC Beach Volleyball NF Ranking (2027 FIVB World Championships qualification, Draft 1): NF 1 / NF 2 = best / "
                      "second best team of the NF in each tournament. NF 1 and NF 2 are separate ranks of the ranking; each counts its best 6 finishes: best 3 AVC + best 3 FIVB "
                      "to start, a higher AVC finish replaces a FIVB one (max 3 FIVB), and up to 1 Multi-sport/Zonal finish counts "
                      "if it is higher than the lowest of the six."),
    },
}


def _pts_key(it):
    return (-it["pts"], -it["date"].toordinal())


def select_best(items: List[dict], cfg: dict) -> List[dict]:
    """The events one line keeps: best points first, later event first on ties, with the caps."""
    out, used, fivb = [], {}, 0
    for it in sorted(items, key=_pts_key):
        if len(out) >= cfg["max_events"]:
            break
        cap = cfg.get("caps", {}).get(it["bucket"])
        if cap is not None and used.get(it["bucket"], 0) >= cap:
            continue
        if it["side"] == "FIVB" and cfg.get("max_fivb") is not None and fivb >= cfg["max_fivb"]:
            continue
        out.append(it)
        used[it["bucket"]] = used.get(it["bucket"], 0) + 1
        fivb += it["side"] == "FIVB"
    return out


def select_wch(items: List[dict], cfg: dict) -> List[dict]:
    """AVC WCh 2027 draft, 5.4: start best 3 AVC + best 3 FIVB, higher AVC replaces FIVB (max 3 FIVB),
    then up to 1 Multi-sport/Zonal finish replaces the lowest if higher."""
    n = cfg["max_events"]
    mz = sorted([i for i in items if i["bucket"] in ("multisport", "zonal")], key=_pts_key)
    avc = sorted([i for i in items if i["side"] == "AVC" and i["bucket"] not in ("multisport", "zonal")], key=_pts_key)
    fivb = sorted([i for i in items if i["side"] == "FIVB" and i["bucket"] not in ("multisport", "zonal")], key=_pts_key)
    cur = avc[:3] + fivb[:3]
    rest = avc[3:]
    # fill free places (fewer than 6 so far), then replace FIVB finishes with higher AVC ones
    while rest and len(cur) < n:
        cur.append(rest.pop(0))
    while rest:
        fv = [c for c in cur if c["side"] == "FIVB"]
        if not fv:
            break
        low = min(fv, key=lambda c: c["pts"])
        if rest[0]["pts"] > low["pts"]:
            cur.remove(low); cur.append(rest.pop(0))
        else:
            break
    if mz:
        if len(cur) < n:
            cur.append(mz[0])
        else:
            low = min(cur, key=lambda c: c["pts"])
            if mz[0]["pts"] > low["pts"]:
                cur.remove(low); cur.append(mz[0])
    return cur


def _why(it: dict, keep: List[dict], cfg: dict) -> str:
    n = cfg["max_events"]
    if it["bucket"] in ("multisport", "zonal") and cfg.get("mode") == "wch":
        return "Only 1 Multi-sport/Zonal result counts, and only if higher than the lowest of the six"
    cap = cfg.get("caps", {}).get(it["bucket"])
    if cap is not None and sum(1 for k in keep if k["bucket"] == it["bucket"]) >= cap:
        return "Only %d Asian Sr Championships counts" % cap if it["bucket"] == "championship" else "Limit for this event type reached"
    if it["side"] == "FIVB" and cfg.get("max_fivb") is not None and sum(1 for k in keep if k["side"] == "FIVB") >= cfg["max_fivb"]:
        return "FIVB limit (%d) reached" % cfg["max_fivb"]
    return "Not among the best %d results" % n


def compute_nf(team_results: List[dict], cfg: dict) -> Dict[str, List[dict]]:
    """
    team_results: one dict per team per event:
      {ev, name, date, side ('AVC'/'FIVB'), bucket, nf, g ('Men'/'Women'), rank, pts, team}
    Returns {'Men': [...], 'Women': [...]}, each row:
      {rank, nf, total, line_totals:[..], events:[{ev,name,date,side,bucket,lines:[{rank,pts,team,sel}|None,..]}]}
    """
    lines_n = cfg.get("lines", 2)
    by_key: Dict[tuple, List[dict]] = {}
    for t in team_results:
        by_key.setdefault((t["g"], t["nf"], t["ev"]), []).append(t)

    per_nf: Dict[tuple, dict] = {}
    for (g, nf, ev), teams in by_key.items():
        teams.sort(key=lambda x: (x["rank"] if x["rank"] is not None else 9999, -x["pts"]))
        first = teams[0]
        rec = per_nf.setdefault((g, nf), {"events": {}})
        rec["events"][ev] = {"ev": ev, "name": first["name"], "date": first["date"], "side": first["side"],
                             "bucket": first["bucket"],
                             "lines": [None] * lines_n}
        for i, t in enumerate(teams[:lines_n]):
            rec["events"][ev]["lines"][i] = {"rank": t["rank"], "pts": t["pts"], "team": t["team"], "sel": False}

    out = {"Men": [], "Women": []}
    wch = cfg.get("mode") == "wch"
    cont = {}                                   # gender -> id of the Continental Championships (latest championship event)
    if wch:
        for (g, nf), rec in per_nf.items():
            for e in rec["events"].values():
                if e["bucket"] == "championship" and (g not in cont or e["date"] > cont[g][0]):
                    cont[g] = (e["date"], e["ev"])
    for (g, nf), rec in per_nf.items():
        evs = sorted(rec["events"].values(), key=lambda e: e["date"])
        totals, alls = [], []
        for i in range(lines_n):
            items = [{"ev": e["ev"], "pts": e["lines"][i]["pts"], "date": e["date"], "side": e["side"],
                      "bucket": e["bucket"], "e": e} for e in evs if e["lines"][i]]
            keep = select_wch(items, cfg) if wch else select_best(items, cfg)
            for it in keep:
                it["e"]["lines"][i]["sel"] = True
            for it in items:
                if not it["e"]["lines"][i]["sel"]:
                    it["e"]["lines"][i]["why"] = _why(it, keep, cfg)
            totals.append(sum(it["pts"] for it in keep))
            alls.append(sum(it["pts"] for it in items))
        if g not in out:
            continue
        if not wch:
            if sum(totals) > 0:
                out[g].append({"nf": nf, "total": sum(totals), "line_totals": totals, "all_total": sum(alls), "events": evs})
            continue
        # World Championships qualification: NF 1 and NF 2 are separate entries of the ranking (draft 6.1)
        for i in range(lines_n):
            if totals[i] <= 0:
                continue
            crank = 9999
            if g in cont:
                ce = rec["events"].get(cont[g][1])
                if ce and ce["lines"][i] and ce["lines"][i]["rank"] is not None:
                    crank = ce["lines"][i]["rank"]
            evi = [dict(e, lines=[e["lines"][i]]) for e in evs if e["lines"][i]]
            out[g].append({"nf": nf, "entry": f"NF {i+1}", "total": totals[i], "line_totals": [totals[i]],
                           "all_total": alls[i], "cont_rank": crank, "events": evi})
    quota = cfg.get("quota", 4)
    for g, rows in out.items():
        if wch:                                 # 7.1 Continental result, 7.2 all points, 7.3 lots
            rows.sort(key=lambda r: (-r["total"], r["cont_rank"], -r["all_total"], r["nf"], r["entry"]))
            key = lambda r: (r["total"], r["cont_rank"], r["all_total"])
        else:
            rows.sort(key=lambda r: (-r["total"], r["nf"]))
            key = lambda r: r["total"]
        prev, rk = None, 0
        for i, r in enumerate(rows):
            k = key(r)
            if k != prev:
                rk, prev = i + 1, k
            r["rank"] = rk
            if wch:
                r["q"] = rk <= quota
        if wch:
            for r in rows:                      # tied on everything: lots needed
                r["lots"] = sum(1 for x in rows if x["rank"] == r["rank"]) > 1
    return out


def team_results_from_careers(cands: dict, careers: dict, fed_of: dict, avc_feds: set,
                              avc_countries: set, ref: date, cfg: dict) -> List[dict]:
    """One row per (event, team) from the players' VIS histories, inside the window."""
    start = ref - timedelta(days=cfg["lookback_days"])
    teams: Dict[tuple, dict] = {}
    for no, lst in careers.items():
        for r in lst:
            if r.points is None or not r.teammate_no or not (start <= r.end_date <= ref):
                continue
            cls = classify_tournament(r.tournament_type, r.organizer_code, r.country_code, avc_countries)
            if cls.side not in cfg["sides"]:
                continue
            if cls.side == "FIVB" and cls.bucket not in cfg.get("fivb_buckets", []):
                continue
            if cls.side == "AVC" and "avc_buckets" in cfg and cls.bucket not in cfg["avc_buckets"]:
                continue
            key = (r.tournament_code, tuple(sorted((no, r.teammate_no))))
            t = teams.setdefault(key, {"ev": r.tournament_code, "name": r.tournament_name, "date": r.end_date,
                                       "side": cls.side, "bucket": cls.bucket, "rank": r.rank,
                                       "players": {}, "nos": key[1]})
            t["players"][no] = (r.points, r.teammate)
            if t["rank"] is None:
                t["rank"] = r.rank
    out = []
    for t in teams.values():
        a, b = t["nos"]
        nfa = fed_of.get(a) or (cands[a].nf if a in cands else "")
        nfb = fed_of.get(b) or (cands[b].nf if b in cands else "")
        if a in cfg.get("exclude_players", ()) or b in cfg.get("exclude_players", ()):
            continue                            # draft 5.7: results of already-qualified athletes, with any partner
        nf = nfa if nfa in avc_feds else (nfb if nfb in avc_feds else None)
        g = (cands[a].gender if a in cands else None) or (cands[b].gender if b in cands else None)
        if not nf or not g:
            continue
        pl = t["players"]
        pts = sum(p for p, _ in pl.values()) if len(pl) == 2 else 2 * next(iter(pl.values()))[0]
        names = []
        for n in (a, b):
            nm = cands[n].name if n in cands else next((m for p_no, (_, m) in pl.items() if p_no != n), n)
            names.append(nm)
        out.append({"ev": t["ev"], "name": t["name"], "date": t["date"], "side": t["side"], "bucket": t["bucket"],
                    "nf": nf, "g": g, "rank": t["rank"], "pts": pts, "team": " / ".join(names)})
    return out


TYPE_LABEL = {"AVC": "AVC", "FIVB": "FIVB"}


def type_of(e: dict) -> str:
    """Column group of an event: AVC / FIVB / Zonal (Multi-sport or Zonal)."""
    return "Zonal" if e["bucket"] in ("multisport", "zonal") else e["side"]


def flat_results(res: dict, cfg: dict) -> List[dict]:
    """Every finish of every entry, one dict each (for the Details sheet and the public page)."""
    out = []
    for g in ("Men", "Women"):
        for r in res.get(g, []):
            for e in r["events"]:
                for i, ln in enumerate(e["lines"]):
                    if not ln:
                        continue
                    label = r.get("entry") or f"NF {i+1}"
                    out.append({"g": g, "nf": r["nf"], "entry": label, "ev": e["name"], "date": e["date"],
                                "type": type_of(e), "rank": ln["rank"], "team": ln["team"], "pts": ln["pts"],
                                "sel": ln["sel"], "why": "" if ln["sel"] else ln.get("why", "")})
    return out
