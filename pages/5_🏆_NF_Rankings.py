"""
pages/5_NF_Rankings.py - National Federation rankings (two presets + editable parameters).
Uses the same data pipeline as the Asian Rankings page.
"""
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

import streamlit as st

import common_ui
from classification import classify_tournament
from vis_parser import parse_tournament_entry_list
from asian_rankings import collect_candidates, all_pairs
from nf_ranking import PRESETS, PRESET_U, PRESET_W, compute_nf, team_results_from_careers
from nf_export import build_nf_workbook

st.set_page_config(page_title="NF Rankings", page_icon="🏆", layout="wide")
common_ui.inject_style()
client = common_ui.require_login()
common_ui.render_sidebar()

st.title("🏆 National Federation Rankings")
st.caption("Points of a federation: the best and second best finished team of the NF in each event (NF 1 / NF 2), "
           "each line keeps its best events. Team points = points of both players.")
common_ui.load_disk_cache()

with st.container(border=True):
    st.subheader("1. Settings")
    name = st.selectbox("Calculation template", [PRESET_U, PRESET_W], key="nf_preset")
    p = PRESETS[name]
    st.info(p["rule_text"])
    if name == PRESET_W:
        st.caption("Follows 'AVC WCh 2027 Qualification System - Draft 1' (section 5). Not yet applied: 5.7 (athletes already "
                   "qualified via the FIVB Entry Ranking) and the Continental Championships tie-break (7.1); ties are broken by total "
                   "points of all eligible finishes (7.2).")
    c1, c2, c3 = st.columns(3)
    ref = c1.date_input(p["ref_label"], value=date.today(), key="nf_ref")
    look = c2.number_input("Lookback (days)", value=p["lookback_days"], min_value=30, step=1, key="nf_look")
    maxev = c3.number_input("Events kept per line", value=p["max_events"], min_value=1, step=1, key="nf_max")
    c4, c5, c6 = st.columns(3)
    maxfivb = c4.number_input("Max from FIVB events", value=p["max_fivb"], min_value=0, step=1, key="nf_fivb",
                              disabled=not p["fivb_buckets"])
    champ = c5.number_input("Max Asian Sr Championships", value=p["caps"].get("championship", 99), min_value=0, step=1, key="nf_champ")
    lines = c6.number_input("Teams per NF per event", value=p["lines"], min_value=1, max_value=3, step=1, key="nf_lines")
    excl_txt = ""
    if name == PRESET_W:
        excl_txt = st.text_area(
            "Athletes already qualified via the FIVB Entry Ranking (draft 5.7) - one per line: VIS player number or name",
            key="nf_excl", height=110,
            help="Their results are not counted with any partner. Names are matched to the players found in the "
                 "events; the table below the ranking shows which were matched and which were not.")
        xf = st.file_uploader("...or upload the list (CSV / Excel / PDF / TXT)", type=["csv", "xlsx", "pdf", "txt"], key="nf_excl_file")
    go = st.button("Calculate NF ranking", type="primary", key="nf_go")


def _mode_key(o):
    return "world" if o["cfg"].get("mode") == "wch" else "underage"


def _default_id(o):
    return "nf-" + _mode_key(o)


def _gh_config():
    try:
        g = st.secrets["github"]
        return g["token"], g["repo"], g.get("branch", "main")
    except Exception:
        return None


def _pg_config():
    """(url, key) from Streamlit secrets [playground] (AVC's own server), or None."""
    try:
        g = st.secrets["playground"]
        return str(g["url"]).strip(), str(g["key"]).strip()
    except Exception:
        return None


def _can_publish():
    return bool(_pg_config() or _gh_config())


def _site_for(o, old_html):
    """The public site with this NF ranking added (or replacing the tab with the same ID)."""
    from public_site import nf_ranking_to_dict, add_ranking, extract_site, new_site
    ss, mk = st.session_state, _mode_key(o)
    title = ss.get("nf_pub_title", "AVC Beach Points Calculator")
    site = (extract_site(old_html) if old_html else None) or new_site(title)
    site["title"] = title
    import re as _re
    rid = _re.sub(r"[^a-z0-9-]+", "-", ss.get(f"nf_pub_id_{mk}", _default_id(o)).strip().lower()).strip("-") or "nf"
    name = ss.get(f"nf_pub_name_{mk}", o["name"]).strip() or o["name"]
    add_ranking(site, nf_ranking_to_dict(rid, name, o["res"], o["cfg"], o["ref"], o["start"]))
    return site


def _publish(o):
    """Read the live index.html (keeps its other rankings), add this ranking, write index.html + how-it-works.html."""
    from public_site import build_site_html, build_explainer_html
    pg, cfg = _pg_config(), _gh_config()
    if not pg and not cfg:
        return None
    if pg:
        import site_publish as sp
        old = sp.read_file(pg[0], pg[1], "index.html")
    else:
        import github_publish as gh
        token, repo, branch = cfg
        old, _ = gh.read_file(repo, "index.html", branch, token)
    site = _site_for(o, old)
    if pg:
        a = sp.write_file(pg[0], pg[1], "index.html", build_site_html(site))
        b = sp.write_file(pg[0], pg[1], "how-it-works.html", build_explainer_html(site))
    else:
        msg = f"NF ranking as of {o['ref']:%d %b %Y}"
        a = gh.write_file(repo, "index.html", branch, token, build_site_html(site), msg)
        b = gh.write_file(repo, "how-it-works.html", branch, token, build_explainer_html(site), msg)
    return "published" if (a or b) else "unchanged"


def _read_names(txt, upl):
    """Lines of text -> list of names / numbers. Spreadsheet and PDF rows are flattened cell by cell."""
    lines = [l.strip() for l in (txt or "").splitlines() if l.strip()]
    if upl is not None:
        n = upl.name.lower()
        try:
            if n.endswith(".xlsx"):
                import openpyxl
                for ws in openpyxl.load_workbook(upl, data_only=True).worksheets:
                    for row in ws.iter_rows(values_only=True):
                        lines += [str(c).strip() for c in row if c is not None and str(c).strip()]
            elif n.endswith(".pdf"):
                import pdfplumber
                with pdfplumber.open(upl) as pdf:
                    for pg in pdf.pages:
                        lines += [l.strip() for l in (pg.extract_text() or "").splitlines() if l.strip()]
            else:
                lines += [l.strip() for l in upl.getvalue().decode("utf-8", "ignore").replace(",", "\n").splitlines() if l.strip()]
        except Exception as e:
            st.warning(f"Could not read {upl.name}: {e}")
    return lines


def _norm(s):
    import re, unicodedata
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return frozenset(t for t in re.split(r"[^a-z0-9]+", s) if len(t) > 1)


def _match_excluded(lines, names):
    """names: {player_no: name}. A line matches a number exactly, or a name when all its words appear in the
    player's name (or all of the player's words in the line). Returns (set of numbers, matched, unmatched)."""
    ex, ok, bad = set(), [], []
    toks = {no: _norm(nm) for no, nm in names.items()}
    for l in lines:
        t = l.strip()
        if t in names:
            ex.add(t); ok.append((l, names[t])); continue
        w = _norm(t)
        hit = [no for no, tk in toks.items() if w and tk and (w <= tk or tk <= w) and len(w & tk) >= 2]
        if len(hit) == 1:
            ex.add(hit[0]); ok.append((l, names[hit[0]]))
        else:
            bad.append((l, len(hit)))
    return ex, ok, bad


def _fetch_teams(no):
    return no, parse_tournament_entry_list(client.get_tournament_entry_list(no))["teams"]


with st.expander("➕ Add a result from a Final Ranking PDF (e.g. 2026 Continental Championships, if VIS has not credited it yet)"):
    lk = common_ui.load_tournament_lookup(client)
    evs_c = sorted([t for t in lk.values() if t["end_main_draw"] and "asian beach volleyball championships" in t["name"].lower()
                    or t["end_main_draw"] and "continental" in t["name"].lower()],
                   key=lambda t: -t["end_main_draw"].toordinal())
    if not evs_c:
        st.caption("No Continental Championships event found in the VIS list - load the tournament list on the Calculator page first.")
    else:
        sel = st.selectbox("Event (entry list used to match players)", evs_c, key="nf_man_ev",
                           format_func=lambda t: f"{t['code']} - {t['name']} ({'W' if t['gender']=='1' else 'M'}, {t['end_main_draw']})")
        try:
            tms = parse_tournament_entry_list(client.get_tournament_entry_list(sel["no"]))["teams"]
            common_ui.render_manual_results(client, tms, key="nf_man")
        except Exception as e:
            st.error(f"Could not load the entry list: {e}")

if go:
    try:
        cfg = dict(p); cfg.update(lookback_days=int(look), max_events=int(maxev), max_fivb=int(maxfivb), lines=int(lines),
                                  caps=({"championship": int(champ)} if champ < 99 else {}))
        lookup = common_ui.load_tournament_lookup(client)
        avc_countries = common_ui.get_avc_country_codes(client)
        avc_feds = common_ui.get_avc_federation_codes(client)
        start = ref - timedelta(days=cfg["lookback_days"])
        events = []
        for t in lookup.values():
            if not t["end_main_draw"] or not (start <= t["end_main_draw"] <= ref) or not t["no"]:
                continue
            cls = classify_tournament(t["type"], t["organizer_code"], t["country_code"], avc_countries)
            if cls.side in cfg["sides"] and ((cls.side == "AVC" and cls.bucket in cfg.get("avc_buckets", [cls.bucket])) or
                                             (cls.side == "FIVB" and cls.bucket in cfg["fivb_buckets"])):
                events.append(t)
        if not events:
            raise RuntimeError("No events found in the window - load the tournament list on the Calculator page first.")
        team_cache = st.session_state.setdefault("rk_team_cache", {})
        todo = [t for t in events if t["no"] not in team_cache]
        bar = st.progress(0.0, text=f"Scanning {len(events)} events...")
        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(_fetch_teams, t["no"]) for t in todo]
            for i, f in enumerate(as_completed(futs), 1):
                try:
                    no, teams = f.result(); team_cache[no] = teams
                except Exception:
                    pass
                bar.progress(i / max(len(futs), 1), text=f"Scanning events {i}/{len(futs)}")
        scanned = [(t, team_cache[t["no"]]) for t in events if t["no"] in team_cache]
        cands = collect_candidates(scanned, avc_feds)
        bar2 = st.progress(0.0, text=f"Loading histories of {len(cands)} players...")
        common_ui.save_disk_cache()
        common_ui.load_careers_bulk(client, list(cands), lookup,
                                    progress=lambda d, n: bar2.progress(d / max(n, 1), text=f"Players {d}/{n}"))
        cache = st.session_state["career_cache"]
        careers = {n: common_ui._with_manual(n, cache.get(n, [])) for n in cands}
        fed_of = common_ui.load_player_federations(client, sorted(cands))
        for n, c in cands.items():
            if fed_of.get(n):
                c.nf = fed_of[n]
        lines_x = _read_names(excl_txt, xf if name == PRESET_W else None) if name == PRESET_W else []
        names_all = {n: c.name for n, c in cands.items()}
        for lst in careers.values():
            for r in lst:
                if r.teammate_no and r.teammate_no not in names_all:
                    names_all[r.teammate_no] = r.teammate
        ex, ex_ok, ex_bad = _match_excluded(lines_x, names_all)
        cfg["exclude_players"] = ex
        tr = team_results_from_careers(cands, careers, fed_of, avc_feds, avc_countries, ref, cfg)
        res = compute_nf(tr, cfg)
        st.session_state["nf_result"] = {"res": res, "cfg": cfg, "ref": ref, "start": start, "name": name, "events": len(events),
                                       "ex_ok": ex_ok, "ex_bad": ex_bad}
        bar.empty(); bar2.empty()
        if st.session_state.get("nf_autopub") and _can_publish():
            try:
                st.session_state["nf_pub_msg"] = _publish(st.session_state["nf_result"])
            except Exception as pe:
                st.session_state["nf_pub_msg"] = f"failed: {pe}"
    except Exception as e:
        st.error(str(e))

out = st.session_state.get("nf_result")
if out:
    res, cfg = out["res"], out["cfg"]
    with st.container(border=True):
        st.subheader("2. Ranking")
        st.caption(f"{out['name']} · {out['start']:%d %b %Y} - {out['ref']:%d %b %Y} · {out['events']} events scanned")
        if out.get("ex_ok") or out.get("ex_bad"):
            with st.expander(f"Excluded athletes (5.7): {len(out['ex_ok'])} matched, {len(out['ex_bad'])} not matched"):
                if out["ex_ok"]:
                    st.dataframe([{"Entered": a, "Matched player": b} for a, b in out["ex_ok"]], hide_index=True)
                if out["ex_bad"]:
                    st.warning("Not matched (no player, or more than one, with this name in the events): " +
                               "; ".join(a + ("" if n == 0 else f" [{n} candidates]") for a, n in out["ex_bad"]))
        tabs = st.tabs([f"Men ({len(res['Men'])})", f"Women ({len(res['Women'])})"])
        for tab, g in zip(tabs, ("Men", "Women")):
            with tab:
                if cfg.get("mode") == "wch":
                    st.dataframe([{"Rank": r["rank"], "NF": r["nf"], "Entry": r["entry"], "Total (best 6)": r["total"],
                                   "Continental rank": (r["cont_rank"] if r["cont_rank"] < 9999 else ""),
                                   "All points": r["all_total"], "Result": ("Qualified" if r.get("q") else "") +
                                   (" - drawing of lots" if r.get("lots") and r.get("q") else "")} for r in res[g]],
                                 use_container_width=True, hide_index=True)
                else:
                    st.dataframe([{"Rank": r["rank"], "NF": r["nf"],
                                   **{f"NF {i+1}": t for i, t in enumerate(r["line_totals"])},
                                   "NF Points": r["total"], "Events": len(r["events"])} for r in res[g]],
                                 use_container_width=True, hide_index=True)
        pick = st.selectbox("Details of a federation", ["-"] + sorted({r["nf"] for g in res for r in res[g]}), key="nf_det")
        if pick != "-":
            for g in ("Men", "Women"):
                for r in res[g]:
                    if r["nf"] == pick:
                        st.markdown(f"**{g} - {pick}** (rank {r['rank']}, {r['total']} pts)")
                        st.dataframe([{"Event": e["name"], "Date": e["date"].strftime("%d-%b-%Y"),
                                       **{(r.get("entry") or f"NF {i+1}"): (f"#{l['rank']} {l['team']} - {l['pts']}{' ✔' if l['sel'] else ''}" if l else "") for i, l in enumerate(e["lines"])}}
                                      for e in r["events"]], use_container_width=True, hide_index=True)
        path = tempfile.mkstemp(suffix=".xlsx")[1]
        build_nf_workbook(path, out["name"], cfg["rule_text"], out["ref"], out["start"], res, cfg)
        with open(path, "rb") as fh:
            st.download_button("⬇️ Download Excel", fh.read(), file_name=f"NF_Ranking_{out['ref']:%Y%m%d}.xlsx",
                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    with st.container(border=True):
        st.subheader("3. Public web page")
        mk = _mode_key(out)
        st.caption("Adds this ranking as a tab of the public page (the other rankings on it are kept; the same ID replaces "
                   "the old tab). Publishing goes to the same place as the Asian Rankings page.")
        c1, c2, c3 = st.columns(3)
        c1.text_input("Site title", value="AVC Beach Points Calculator", key="nf_pub_title")
        c2.text_input("Tab name", value=out["name"], key=f"nf_pub_name_{mk}")
        c3.text_input("ID (used in the link)", value=_default_id(out), key=f"nf_pub_id_{mk}",
                      help="Letters, digits and dashes. An existing ID replaces that tab.")
        st.markdown("**Publish directly**" + (" (asianvolleyball.com)" if _pg_config() else " (GitHub Pages)" if _gh_config() else ""))
        if _can_publish():
            st.checkbox("Publish automatically after every *Calculate NF ranking*", key="nf_autopub",
                        help="Each calculation then updates the live page (keeping the other rankings on it).")
            if st.button("Publish now", type="primary", key="nf_pub_now"):
                try:
                    st.session_state["nf_pub_msg"] = _publish(out)
                except Exception as pe:
                    st.session_state["nf_pub_msg"] = f"failed: {pe}"
            m = st.session_state.get("nf_pub_msg")
            if m == "published":
                st.success("Live page updated." + (" Open it: " + _pg_config()[0].rsplit("/", 1)[0] + "/" if _pg_config() else ""))
            elif m == "unchanged":
                st.info("Nothing changed - the live page already shows this ranking.")
            elif m:
                st.error(f"Publish {m}")
        else:
            st.caption("Publishing is not set up: add the [playground] key (or a GitHub token) to the app's secrets - "
                       "the same as for the Asian Rankings page.")
        with st.expander("Or make the files by hand"):
            old_file = st.file_uploader("Current index.html (keeps your other rankings)", type=["html"], key="nf_pub_old")
            if st.button("Make updated index.html", key="nf_pub_make"):
                site = _site_for(out, old_file.getvalue().decode("utf-8", "ignore") if old_file else None)
                st.session_state["nf_pub_files"] = (build_site_html(site), build_explainer_html(site))
            files = st.session_state.get("nf_pub_files")
            if files:
                d1, d2 = st.columns(2)
                d1.download_button("⬇️ index.html", files[0].encode("utf-8"), file_name="index.html", mime="text/html", key="nf_dl_idx")
                d2.download_button("⬇️ how-it-works.html", files[1].encode("utf-8"), file_name="how-it-works.html", mime="text/html", key="nf_dl_how")
