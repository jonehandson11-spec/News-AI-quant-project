"""Verify the public aggregate results with Python 3. No downloads or private data."""
import json
from math import fsum, isclose
from pathlib import Path


def check(ok, label):
    if not ok:
        raise ValueError(label)


def gain(base, model):
    return 100 * (1 - model / base)


def verify_mae(row, key="candidate_mae", result="gain_pct"):
    expected = gain(row["baseline_mae"], row[key])
    check(isclose(expected, row[result], abs_tol=1e-8), f"Incorrect {result}")


def verify_months(row):
    verify_mae(row)
    data = row["monthly"]
    check(len({r["month"] for r in data}) == row["months"] == len(data), "Month count")
    check(sum(r["n"] for r in data) == row["n"], "Case observations")
    b = fsum(r["control_abs_sum"] for r in data)
    m = fsum(r["model_abs_sum"] for r in data)
    check(isclose(b / row["n"], row["baseline_mae"]), "Baseline error")
    check(isclose(m / row["n"], row["candidate_mae"]), "Candidate error")
    check(sum(r["model_abs_sum"] < r["control_abs_sum"] for r in data) == row["wins"], "Wins")
    for r in data:
        reduced = gain(b - r["control_abs_sum"], m - r["model_abs_sum"])
        check(isclose(reduced, r["omitting_pct"], abs_tol=1e-8), "Omitted month")
    for year, item in row["matched_months"].items():
        sample = [r for r in data if r["month"][:4] == year and r["month"][5:] in item["months"]]
        change = gain(fsum(r["control_abs_sum"] for r in sample), fsum(r["model_abs_sum"] for r in sample))
        check(isclose(change, item["gain_pct"], abs_tol=1e-8), "Matched months")
    return [r["month"] for r in data if r["omitting_pct"] <= 0]


def check_days(session, asset):
    row=session[asset]
    days=row["daily_errors"]
    check(len({d[0] for d in days}) == len(days) == session["days"], "Session count")
    check(sum(d[1] for d in days) == session["hours"], "Hours on paired sessions")
    total=[fsum(d[i] for d in days) for i in (2,3,4)]
    for amount,key in zip(total,("baseline_mae","gated_mae","guard_mae")):
        check(isclose(amount/session["hours"],row[key]),"Paired daily totals")
    verify_mae(row, "guard_mae", "guard_gain_pct")
    check(0 <= row["guard_hours"] <= row["active_hours"],"Trigger subset")
    omitted=[gain(total[0]-d[2], total[1]-d[3]) for d in days]
    print(session["period"], asset, "best original gate gain after omitting a day", round(max(omitted),3))


def check_world(study):
    """Reconcile the archived headline counts and time-matched errors."""
    counts = study["archive"]
    check(sum(counts["decisions"].values()) == counts["candidates"], "RSS screening")
    check(counts["decisions"]["verified_pair"] == counts["previously_observed"],
          "Prior first-display coverage")
    check(set(study["coverage"]) == {"bbc", "both"}, "World source groups")
    for group, row in study["coverage"].items():
        old, new, change = row["before"], row["after"], row["change"]
        check(old["titles"] + change["entered"] == new["titles"], "Paired titles")
        for key in ["hours", "days"]:
            check(new[key] - old[key] == change["extra_"+key] >= 0, "Net coverage")
            check(change["extra_"+key] <= change["covered_"+key] <= new[key] <= study[key],
                  "Coverage bounds")
        check(change["entered"] + counts["outside_test_windows"] == counts["previously_observed"],
              "Matched publication windows")
    for phase in ("before", "after"):
        check(study["coverage"]["both"][phase]["titles"] ==
              study["sina_titles"] + study["coverage"]["bbc"][phase]["titles"], "Source reconciliation")
    check(set(study["assets"]) == {"Brent", "WTI"}, "Paired assets")
    for asset, groups in study["assets"].items():
        check(set(groups) == {"bbc", "both"}, "Asset coverage")
        check(groups["bbc"]["market"]["base_mae"] == groups["both"]["market"]["base_mae"],
              "Different market errors")
        for row in groups.values():
            check(set(row) == {"market", "existing", "counts"}, "Reference models")
            for name, result in row.items():
                check(result["n"] == study["hours"] and result["days"] == study["days"], "Matched sample")
                check(result["mae"] == row["market"]["mae"], "Changed candidate")
                check(isclose(gain(result["base_mae"], result["mae"]), result["gain_pct"], abs_tol=1e-8),
                      f"{asset} {name} MAE change")
                low, high = result["ci"]
                check(low <= high, "Interval order")


def check_terminal(t):
    c, e, scan = t["coverage"], t["exposure"], t["scan"]
    check((t["hours"], t["days"], t["folds"]) == (7903, 404, 22), "Time folds")
    check(scan["pages"] * 100 == scan["rows"] == 114000, "Scan size")
    check(c["novel"] <= c["history"] <= scan["retained"] <= scan["rows"], "History counts")
    check(c["titles"] == c["sina"] + c["bbc"] == c["history"] + c["archive"], "Source counts")
    check(0 <= c["observed"] <= c["titles"] and 0 <= c["proxies"] <= c["titles"], "Evidence counts")
    check(c["hours"] == e["arrival"] + e["delayed_first"] + e["only_reused"], "Reuse")
    check(c["hours"] + e["empty"] == t["hours"] and c["days"] <= t["days"], "Coverage")
    all_new, group = (t["new_days"][k] for k in ("all", "expectation"))
    check(0 < group["n"] <= all_new["n"] <= c["hours"], "Subset hours")
    check(0 < group["days"] <= all_new["days"] <= t["days"] - t["baseline_days"], "Subset days")
    check(group["titles"] <= all_new["titles"] <= c["titles"], "Subset titles")
    for asset in ("Brent", "WTI"):
        r = t["assets"][asset]
        check(r["market"]["mae"] == r["content"]["mae"], "Candidate MAE")
        check(r["market"]["base_mae"] == r["prior"]["base_mae"] == r["expanded"]["base_mae"], "Market MAE")
        check(r["increment"]["base_mae"] == r["prior"]["mae"] and
              r["increment"]["mae"] == r["expanded"]["mae"], "Expanded MAE")
        for sample in (t, all_new, group):
            scores = sample["assets"][asset]
            expected = {"increment", "content"}
            if sample is t:
                expected.update(["market", "prior", "expanded"])
            check(set(scores) == expected, "Comparison models")
            for name, row in scores.items():
                check(row["n"] == sample.get("n", t["hours"]) and row["days"] == sample["days"], "Paired size")
                check(isclose(gain(row["base_mae"], row["mae"]), row["gain_pct"], abs_tol=1e-8), name)
                lo, hi = row["ci"]
                check(lo <= hi, "Interval order")


def check_supplement(t, g, new):
    check(g["rows"] == 100 * g["pages"] == 3200, "Supplement pages")
    check(g["added_titles"] + g["excluded"] == g["retained"] <= g["rows"], "Supplement selection")
    check(g["uncovered"] == t["days"] - t["coverage"]["days"] == g["pages"] + g["skipped"], "Uncovered days")
    for k in ("titles", "hours", "days"):
        check(g["coverage"][k] == t["coverage"][k] + g["added_" + k], "Net addition " + k)
    check(t["days"] - g["coverage"]["days"] == g["remaining"], "Remaining days")
    check(new["hours"] == t["hours"] and new["folds"] == t["folds"], "Refit sample")
    def rows(values, n, days):
        for r in values:
            check(r["n"] == n and r["days"] == days, "Comparison size")
            check(isclose(gain(r["base_mae"], r["mae"]), r["gain_pct"], abs_tol=1e-8), "MAE change")
            l, h = r["ci"]
            check(l <= h, "Interval order")
    for a in ("Brent","WTI"):
        s = g["assets"][a]
        extra = g["sensitivity"][a]
        check(sum(extra[k] for k in ("better","worse","equal")) == t["days"], "Paired days")
        rows([extra["affected"]], g["added_hours"], g["added_days"])
        check(extra["leave_one_day_range"][0] <= extra["leave_one_day_range"][1], "Omitted day range")
        check(set(s) == {"market","both","count"}, "Three comparators")
        rows(s.values(), t["hours"], t["days"])
        check(len({r["mae"] for r in s.values()}) == 1, "Candidate predictions")
        check(isclose(s["both"]["base_mae"], t["assets"][a]["market"]["mae"], abs_tol=1e-10), "Prior study")
        check(isclose(s["market"]["base_mae"], t["assets"][a]["market"]["base_mae"], abs_tol=1e-10), "Price reference")
        for k, n, days in [("full", t["hours"], t["days"]), ("arrival", t["exposure"]["arrival"], 358)]:
            r = new["assets"][a][k]
            rows(r.values(), n, days)
            check(r["mask"]["mae"] == r["value"]["base_mae"], "Matching masks")
            check(r["combined"]["mae"] == r["value"]["mae"] and
                  r["combined"]["base_mae"] == r["mask"]["base_mae"], "Matching counts")


def check_second(t, previous, current, december=False):
    s = current
    check(s["pages"] * 100 == s["rows"] == (500 if december else 1200), "Supplement scan")
    check(s["retained"] == s["expired"] + s["eligible"] and
          s["eligible"] == s["added_titles"] + s["outside"], "Candidate exclusions")
    check(s["first_version_proven"] == 0 and
          max(s["modified"], s["proxy"]) <= s["added_titles"], "Version evidence")
    if december:
        check(s["added_titles"] == 27 and s["added_hours"] == 22 and s["added_days"] == 3, "December net")
        check(s["eia_entered"] == 11 and s["eia_hours"] == 3, "EIA release")
    else:
        check(s["bbc_leads"] == 2 and s["bbc_added"] == 0, "Cross-source review")
    for k in ("titles", "hours", "days"):
        check(previous["coverage"][k] + s["added_" + k] == s["coverage"][k], "Additional " + k)
    check(s["coverage"]["days"] + s["remaining"] == t["days"], "Uncovered days")
    check(0 < s["eia_entered"] <= s["added_titles"] and
          0 < s["eia_hours"] <= s["added_hours"], "Bulletin concentration")
    for a in ("Brent", "WTI"):
        for part, n, days in [("all", t["hours"], t["days"]),
                              ("new_hours", s["added_hours"], s["added_days"])]:
            p = s["assets"][a][part]
            for name in ("market", "count", "both"):
                r = p[name]
                check(r["n"] == n and r["days"] == days, "Matching clocks")
                check(r["mae"] == p["market"]["mae"], "Common forecast")
                check(isclose(gain(r["base_mae"], r["mae"]), r["gain_pct"], abs_tol=1e-8), "Paired improvement")
                lo, hi = r["ci"]
                check(lo <= hi, "Interval order")
            check(p["better"] + p["worse"] + p["equal"] == days, "Paired day count")
            check(p["leave_one_day_range"][0] <= p["leave_one_day_range"][1], "Omitted-day range")
            if december:
                check(isclose(gain(p["both"]["base_mae"], p["without_eia_mae"]),
                              p["without_eia_vs_08"], abs_tol=1e-8), "Drop EIA, prior reference")
                check(isclose(gain(p["market"]["mae"], p["without_eia_mae"]),
                              p["without_eia_vs_full"], abs_tol=1e-8), "Drop EIA, original model")
                check(-100 < p["without_eia_vs_count"] < 100, "Rebuilt count comparison")
            if part == "all":
                ref = (previous["assets"][a]["all"] if december else previous["assets"][a])["market"]
                check(isclose(ref["mae"], p["both"]["base_mae"], abs_tol=1e-10), "Prior edition reference")
                check(isclose(ref["base_mae"], p["market"]["base_mae"], abs_tol=1e-10), "Price reference")


def check_refinery(data):
    p = data['dec_supplement']
    raw = data['edge_supplement']
    c = data['refinery_control']
    v = data['refinery_value']['assets']
    check(raw['rows'] == raw['pages'] * 100 == 500 and raw['retained'] == raw['added_titles'] + 1 == 16,
          'Supplement candidates')
    check(raw['first_version_proven'] == 0 and raw['added_titles'] - c['batch_entered'] == 13,
          'Provenance and topic exclusions')
    for k in ('titles', 'hours', 'days'):
        check(p['coverage'][k] + raw['added_'+k] == raw['coverage'][k] == c['coverage']['original'][k],
              'Reconciled '+k)
    orig, batch, clean = (c['coverage'][k] for k in ('original','batch','all'))
    check(orig['titles'] - c['entered'] == clean['titles'] and orig['titles'] - c['batch_entered'] == batch['titles']
          and c['batch_entered'] <= c['entered'] <= c['identified'], 'Filtered titles')
    check(orig['hours'] == batch['hours'] == clean['hours'] + c['lost_hours'] and
          clean['hours'] + c['no_news_hours'] == 7903 and orig['days'] == batch['days'] == clean['days'] + 1,
          'Clock coverage after correcting terminology')
    def paired(r, n, days):
        check(r['n'] == n and r['days'] == days and r['ci'][0] <= r['ci'][1] and
              isclose(gain(r['base_mae'], r['mae']), r['gain_pct'], abs_tol=1e-8), 'Paired test')
    def same(x,y):
        check(isclose(x,y,rel_tol=0,abs_tol=1e-10),'Prior result or common forecast')
    for a in ('Brent','WTI'):
        for part,n,days in [('full',7903,404),('new',23,4),('mineral',c['affected_hours'],c['affected_days'])]:
            runs=c['stats'][a][part]
            for name,r in runs.items():
                paired(r,n,days)
                if name.startswith('all_'):
                    same(r['mae'],runs['all_vs_market']['mae'])
            if part == 'full':
                same(runs['all_vs_market']['base_mae'],p['assets'][a]['all']['market']['base_mae'])
                same(runs['all_vs_both']['base_mae'],p['assets'][a]['all']['market']['mae'])
                same(runs['all_vs_expanded']['base_mae'],raw['assets'][a]['all']['market']['mae'])
        for sample,n,days in [('all',7903,404),('new_hours',23,4)]:
            for r in raw['assets'][a][sample].values():
                paired(r,n,days)
        for z,ref,n,days in [(v[a],c['stats'][a]['full']['all_vs_all_count'],7903,404),
                (data['dec_value']['assets'][a]['all'],p['assets'][a]['all']['count'],7903,404),
                (data['dec_value']['assets'][a]['new_hours'],p['assets'][a]['new_hours']['count'],22,3)]:
            for r in z.values():
                paired(r,n,days)
            same(z['values_vs_mask']['mae'],ref['mae'])
            same(z['mask_vs_counts']['base_mae'],ref['base_mae'])
            same(z['mask_vs_counts']['mae'],z['values_vs_mask']['base_mae'])
            same(z['values_vs_counts']['gain_pct'],ref['gain_pct'])


def check_scenario(data):
    s=data['scenario']
    raw=s['scan']
    p=data['refinery_control']
    check(raw['rows']==100*raw['pages']==400 and raw['retained']==raw['added_titles']==9,'Page scan')
    check(raw['first_version_proven']==0 and raw['added_days']==2 and raw['added_hours']==9,'Time evidence')
    for k in ('titles','hours','days'):
        check(p['coverage']['all'][k]+raw['added_'+k]==s['coverage'][k],'Supplement reconciliation')
        check(p['coverage']['all'][k]+s['subset_delta'][k]==s['subset'][k]<=s['coverage'][k],'Nested subgroup')
    check(s['scope']['entered']<=s['scope']['eligible']==14 and s['scope']['trained']<=14,'Flagged sample')
    def same(a,b):
        check(isclose(a,b,abs_tol=1e-10,rel_tol=0),'Common denominator or estimate')
    for a in ('Brent','WTI'):
        affected=s['scope']['by_asset'][a]
        check(affected['articles']<=s['scope']['entered'] and
              0<=affected['lost_direction']<=affected['hours'],'Active direction count')
        for k,n,days in [('full',7903,404),('affected',affected['hours'],affected['days'])]:
            runs=s['stats'][a][k]
            row=runs['primary_vs_baseline']
            for name,r in runs.items():
                check(r['n']==n and r['days']==days and r['ci'][0]<=r['ci'][1],'Scenario sample')
                same(gain(r['base_mae'],r['mae']),r['gain_pct'])
                if name.endswith('_vs_baseline'):
                    same(r['base_mae'],row['base_mae'])
                if name.startswith('primary_vs_'):
                    same(r['mae'],row['mae'])
            if k=='full':
                same(runs['primary_vs_market']['base_mae'],p['stats'][a]['full']['all_vs_market']['base_mae'])
                prior=s['increment'][a]
                same(prior['base_mae'],p['stats'][a]['full']['all_vs_market']['mae'])
                same(prior['mae'],row['base_mae'])
                same(prior['gain_pct'],gain(prior['base_mae'],prior['mae']))
            z=s['attribution'][a][k]
            same(z['inputs_pct']+z['fit_pct'],row['gain_pct'])
            same(z['old_sum']/n,row['base_mae'])
            same(z['new_sum']/n,row['mae'])
        parts=s['attribution'][a]
        for key in ('n','old_sum','new_sum'):
            same(parts['affected'][key],parts['missing'][key]+parts['retained'][key])
            same(parts['full'][key],parts['affected'][key]+parts['other'][key])
        check(parts['missing']['n']==affected['lost_direction'],'Missing direction row count')
        same(parts['other']['inputs_pct'],0)


def check_risk_values(data):
    s=data['risk']
    check(s['coverage']==data['scenario']['coverage'] and s['folds']==22,'Risk reference')
    t=s['text']
    check(t['candidates']==4006 and t['active']==t['excluded']+t['reviewed']==82 and
          t['reviewed']==t['all']['articles']==73,'Screened evidence')
    for r in [t['all'],*t['entered'].values()]:
        check(r['votes']==sum(r[k] for k in ('same','opposite','none','unclear','disagree')),'Direction partition')
        check(r['proxy']<=r['articles']<=r['votes'] and r['modified']<=r['articles'],'Version subset')
    x=t['entered']
    for k in ('votes','same','opposite','none','unclear','disagree'):
        check(x['original'][k]==x['guard'][k]+x['removed'][k],'Direction count')
    check(x['original']['articles']<=t['reviewed'] and x['original']['hours']<=s['coverage']['hours'],'Review scope')
    for asset in ('Brent','WTI'):
        z=s['support'][asset]
        check(z['net_change']<=z['active_hours']<=z['hours']<=s['coverage']['hours'] and
              z['active_titles']<=z['titles']<=s['coverage']['titles'],'Topic scope')
        stats=s['stats'][asset]
        check(set(stats)=={'risk_neutral','risk_topics_zero','all_zero'},'Controls')
        for r in stats.values():
            check((r['n'],r['days'])==(7903,404) and r['ci'][0]<=r['ci'][1],'Risk panel')
            check(isclose(r['mae'],data['scenario']['increment'][asset]['mae'],abs_tol=1e-10,rel_tol=0),'Original forecast')
            check(isclose(gain(r['base_mae'],r['mae']),r['gain_pct'],abs_tol=1e-9,rel_tol=0),'Risk comparison')


def check_field_trial(data):
    s = data["field_trial"]
    check((s["planned"], s["paired"], s["skipped"], s["sessions"]) == (9, 7, 2, 1),
          "Short prospective sample")
    check(s["planned"] == s["paired"] + s["skipped"] and s["settled"] == s["paired"],
          "Unmatched paired predictions")
    check(s["settlement_batches"] == 6 and s["date_utc"] == "2026-12-14",
          "Settlement batches or day")
    check(set(s["errors_pp"]) == {"Brent", "WTI"}, "Crude coverage")
    for r in s["errors_pp"].values():
        for key in ("original", "fresh"):
            m = r[key]
            check(set(m) == {"news_count", "age", "full"} and
                  all(0 <= v < 100 for v in m.values()), "MAE layers")
            check(isclose(r[key + "_content_gain"], m["age"] - m["full"], abs_tol=1e-10),
                  "Conditional content difference")
        check(isclose(r["filter_gain"], r["original"]["full"] - r["fresh"]["full"], abs_tol=1e-10),
              "Paired MAE difference")
        lo, hi = r["without_one_batch"]
        check(lo <= r["filter_gain"] <= hi and r["market"] > 0 and r["zero"] > 0, "Sensitivity")
    m = s["market_coverage"]
    check(m["hours"] == 7903 and m["days"] == 404 and m["observable_pairs"] == 0,
          "Historical market coverage")
    check(m["both_positive"] + m["only_brent"] == m["brent_positive"] and
          m["both_positive"] + m["only_wti"] == m["wti_positive"] and
          m["both_positive"] + m["only_brent"] + m["only_wti"] + m["neither"] == m["hours"] and
          all(0 <= v <= m["hours"] for v in m.values()), "Historical volume partition")


def check_six_window(data):
    p = data["six_window"]
    s = p["batch"]
    old, new = p["previous"], p["coverage"]
    check(p["hours"] == 7903 and p["days"] == 404 and p["folds"] == 22, "Test calendar")
    check(s["pages"] == 6 and s["rows"] == 600 and s["entered"] == s["retained"] == 27
          and s["first_version_proven"] == 0 and s["modified"] == 5
          and sum(s["types"].values()) == s["retained"], "New pages")
    check(old == dict(titles=2855, hours=3658, days=402) and
          new == dict(titles=old["titles"] + s["entered"], hours=old["hours"] + s["added_hours"],
                      days=old["days"] + s["added_days"]), "News coverage")
    check(s["affected_hours"] == s["added_hours"] + s["overlap_hours"] == 29
          and new["hours"] + p["uncovered"] == p["hours"] and p["uncovered"] == 4219
          and new["days"] == p["days"], "Hours counted twice or missed")
    check(set(p["results"]) == {"Brent", "WTI"}, "Asset pair")
    for comparisons in p["results"].values():
        check(set(comparisons) == {"base", "counts", "masked", "market"}, "Matched comparisons")
        for label, row in comparisons.items():
            check(0 < row["mae"] == comparisons["base"]["mae"] and row["base_mae"] > 0, label)
            check(isclose(gain(row["base_mae"], row["mae"]), row["gain_pct"], abs_tol=1e-9), label)
            lo, hi = row["ci"]
            check(lo <= row["gain_pct"] <= hi and row["n"] == p["hours"]
                  and row["days"] == p["days"], "Paired days")


def check_weekly_positions(data):
    p = data["weekly_positions"]
    b, w, joint = p["Brent"], p["WTI"], p["both"]
    check(p["batches"] == 7 and p["records"] == 4033 and p["unique_titles"] == 4022,
          "Existing weekly position screen")
    check(p["candidates"] == p["opening_sentences"] + p["headings"] ==
          b["n"] + w["n"] + joint["n"] == 18, "Disjoint groups")
    check(b["n"] == b["complete"] + b["partial"] == 11 and b["complete"] == 9
          and b["matched_fields"] == 2 * b["complete"] + b["partial"] == 20,
          "Brent available measures")
    check(w["n"] == w["two_markets"] + w["single_market"] + w["unmatched"] == 6
          and (w["two_markets"], w["single_market"], w["unmatched"]) == (3, 2, 1),
          "WTI scopes")
    check(w["both_methods"] + w["change_columns_only"] + w["balance_difference_only"]
          == w["n"] - w["unmatched"] == 5, "WTI signed movements")
    check(joint["n"] == 1 and joint["components"] == 4 and joint["numeric_fit"] == 1, "Joint evidence")
    check(p["first_versions"] == p["new_model_inputs"] == 0, "Evidence ceiling")


def check_forward_reuse(data):
    p = data["forward_reuse"]
    check(p["date_utc"] == data["field_trial"]["date_utc"] and p["sessions"] == 1, "Single session")
    check(p["hours"] == 10 and p["hours"] + p["skipped"] == p["opportunities"] == 19, "Available hours")
    check(p["fresh_subset"] == data["field_trial"]["settled"] == 7 and
          p["fresh_subset"] < p["settlement_batches"] == 9, "Overlapping subset")
    check(set(p["assets"]) == {"Brent", "WTI"}, "Paired assets")
    check(sum(v["appearances"] for v in p["assets"].values()) == p["article_appearances"] == 177, "Article uses")
    check(p["distinct_ids"] == 32, "Unique article IDs across windows and oils")
    for asset, v in p["assets"].items():
        m = v["mae_pp"]
        check(all(value >= 0 for value in m.values()), "Nonnegative absolute errors")
        for key, prev, cur in [("count","market","news_count"), ("age","news_count","age"),
                               ("content","age","full"), ("net","market","full")]:
            check(isclose(m[prev]-m[cur], v[key+"_gain_pp"], abs_tol=1e-12), asset+" "+key)
        check(isclose(fsum(v[k+"_gain_pp"] for k in ("count","age","content")),
                      v["net_gain_pp"], abs_tol=1e-12), "Layer reconciliation")
        check(sum(v["groups"].values()) == v["appearances"] and
              set(v["groups"]) == {"trained","carried","first"} and
              0 <= v["groups"]["first"] <= p["distinct_ids"], "Disjoint groups")
        check(0 <= v["full_wins"] <= p["hours"] and v["first_only_mean_abs_shift_pp"] >= 0
              and 0 <= v["first_only_sign_flips"] <= p["hours"], "Sensitivity scope")


def check_tree_study(data):
    p = data["tree_study"]
    ref = data["six_window"]
    check((p["hours"], p["days"], p["folds"]) == (ref["hours"], ref["days"], ref["folds"]) == (7903, 404, 22), "Test cohort")
    check((p["trees"], p["replicates"]) == (96, 5000), "Parameters")
    close = data["forward_close"]
    check((close["hours"], close["sessions"], close["fresh_subset"]) == (11, 1, 7), "Forward sample")
    check(close["distinct_ids"] == data["forward_reuse"]["distinct_ids"] == 32 and
          close["appearances"] == data["forward_reuse"]["article_appearances"] + 2 == 179, "Reused story")
    for asset, delta in (("Brent", 0.060344), ("WTI", 0.144340)):
        m = p["assets"][asset]["metrics"]
        q = p["assets"][asset]["comparisons"]
        check(len(m) == 12 and len(q) == 14 and all(x["rmse"] >= x["mae"] > 0 for x in m.values()), "Errors")
        for key, result in q.items():
            candidate, base = key.split("_vs_")
            value = gain(m[base]["mae"], m[candidate]["mae"])
            check(isclose(value, result["mae_reduction_pct"], abs_tol=1e-8), key)
            check(sum(result["days_" + word + "_mae"] for word in ("lower","equal","higher")) == p["days"], "Daily pairs")
            lo, hi = result["ci95_pct"]
            check(lo <= hi, "Interval order")
        original = ref["results"][asset]["market"]
        check(isclose(m["ridge_full"]["mae"], original["mae"]) and
              isclose(m["ridge_market"]["mae"], original["base_mae"]), "Matched reference")
        obs = close["mae_pp"][asset]
        check(round(obs["full"] - obs["market"], 6) == delta, "Forward delta")
        extra = close["additional_model"]
        check(extra["model"] == "pooled_xgb" and extra["sessions"] == close["sessions"]
              and extra["same_hours"] == close["hours"] == extra["verified_forecasts"] // 4
              and extra["verified_forecasts"] == 44, "XGBoost sample")
        check(extra["features"] == {"historical_full": 20, "forward_full": 23}, "Separate feature sets")
        x = extra["assets"][asset]
        check(0 <= x["winning_hours"] <= extra["same_hours"] and
              isclose(x["market_mae_pp"] - x["full_mae_pp"], x["net_gain_pp"], abs_tol=1e-10),
              "XGBoost gain")


def verify_pressure(data):
    q = data["pressure_review"]
    check(q["mode"] == "archived_input_review" and q["sessions"] == 13, "Separate replay cohort")
    check(q["checked_values"] == 4 * q["paired_hours"] == 948, "Two assets and two horizons")
    check(q["outer_days_1h_observed_in_train_and_test"] == 2 <= q["outer_days"] == 10, "Fold support")
    for key in ("pressure_1h", "pressure_6h"):
        row = q[key]
        check(0 < row["days"] <= q["sessions"] and row["days"] <= row["hours"], "Days")
        check(row["articles"] <= row["hour_article_pairs"] >= row["hours"], "Article reuse")
        for asset in ("Brent", "WTI"):
            counts = row["breakdown"][asset]
            check(min(counts.values()) >= 0 and sum(counts.values()) == q["paired_hours"], "Missing windows")
            check(counts["present"] == row["hours"], "Coverage")
    short, long = q["pressure_1h"], q["pressure_6h"]
    check(short["articles"] == short["hours"] == 4 and long["hours"] == 30, "Paired inputs")
    check(long["hour_article_pairs"] - long["articles"] == 85, "Repeated contributions")
    d = q["direction_review"]
    check(d["articles"] == long["articles"] == 38 and d["sentences"] == 57, "Text sample")
    rows = list(d["by_channel"].values())
    check(all(0 <= v["supported"] <= v["checks"] for v in rows), "Evidence counts")
    check(sum(v["checks"] for v in rows) == d["checks"] == d["supported"] + d["unsupported_here"] == 62, "Votes")
    check(sum(v["supported"] for v in rows) == d["supported"] == 9, "Direct support")
    check(d["stories_with_direct_support"] <= d["supported"] <= d["any_reviewed_sentence"] == 11, "Reviewed context")


def verify_denominator(data):
    q = data["static_denominator"]
    base = data["six_window"]
    check(q["coverage"] == base["coverage"], "Article panel")
    check((q["hours"], q["days"], q["folds"], q["boot"]) == (7903, 404, 22, 4000), "Same test hours")
    check(set(q["assets"]) == {"Brent", "WTI"}, "Asset pair")
    for a, record in q["assets"].items():
        kinds = record["hour_types"]
        check(sum(kinds.values()) == q["hours"] and kinds["empty"] == base["uncovered"], "Coverage")
        check(kinds["mixed"] == {"Brent": 1281, "WTI": 971}[a], "Changed input hours")
        scores = record["contrasts"]
        check(set(scores) == {"full", "counts", "masked"}, "Three comparisons")
        for name, result in scores.items():
            previous = base["results"][a]
            expected = previous["counts"]["mae"] if name == "full" else previous[name]["base_mae"]
            check(isclose(expected, result["base_mae"], abs_tol=1e-10), "Prior reference")
            check(result["mae"] == scores["full"]["mae"], "Candidate MAE")
            check(isclose(gain(result["base_mae"], result["mae"]), result["gain_pct"], abs_tol=1e-8), "Reduction")
            check(result["ci"][0] <= result["gain_pct"] <= result["ci"][1], "Reported interval")
    inv = q["inventory"]
    check((inv["entered"], inv["reviewed"], inv["hours"]) == (5, 6, 24), "Inventory articles")
    check(inv["changed_hours"] == {"Brent": 12, "WTI": 24}, "Inventory input checks")


def verify_qualifiers(data):
    q = data["supply_qualifiers"]
    prev = data["six_window"]
    check(q["coverage"] == prev["coverage"], "Historical panel")
    check((q["cases"], q["hours"], q["folds"], q["boot"]) == (4, 7903, 22, 4000), "Paired design")
    check(set(q["assets"]) == {"Brent", "WTI"}, "Asset set")
    for a, record in q["assets"].items():
        n = {"Brent": 3, "WTI": 4}[a]
        check(record["titles"] == record["changed_days"] == n, "Story support")
        check(record["lost_hours"] == 12 and record["changed_hours"] == 6*n, "Pressure support")
        check(0 <= record["unchanged_pred_shift"] <= q["hours"]-record["changed_hours"], "Refit scope")
        for key in ("refit", "fixed"):
            r = record[key]
            check(isclose(r["base_mae"], prev["results"][a]["counts"]["mae"], abs_tol=1e-10), "Prior MAE")
            check(isclose(gain(r["base_mae"], r["mae"]), r["gain_pct"], abs_tol=1e-10), "Gain")
            check(r["ci"][0] < 0 < r["ci"][1], "Reported interval")
        v = record["components"]
        check(isclose(v["numeric"] + v["mask"], record["fixed"]["gain_pct"], abs_tol=1e-10), "Frozen inputs")
        check(isclose(sum(v.values()), record["refit"]["gain_pct"], abs_tol=1e-10), "Two-order sum")
        check(isclose(record["refit_changed"] + record["refit_unchanged"], v["refit"], abs_tol=1e-10), "Refit partition")


def verify_mask_weight(data):
    q, prev = data["mask_weight"], data["six_window"]
    check(q["scope"] == "historical_sensitivity_on_reused_sample", "Historical scope")
    check(q["coverage"] == prev["coverage"] and q["hours"] == prev["hours"], "Matched panel")
    check((q["folds"], q["boot"], q["hours"]) == (22, 4000, 7903), "Time folds and draws")
    check((q["original_copies"], q["merged_copies"]) == ([9, 2], [1, 1]), "Flag counts")
    check(q["primary"] == ["masked_one", "full_one"], "Primary comparison")
    check(q["secondary"] == [["masked", "full"], ["full", "full_one"], ["masked", "masked_one"]],
          "Reference and flag comparisons")
    check(set(q["assets"]) == {"Brent", "WTI"}, "Paired assets")
    groups = {"with_news": (3684, 404), "without_news": (4219, 402)}

    def equal(x, y, label):
        check(isclose(x, y, rel_tol=0, abs_tol=1e-10), label)

    for asset, scores in q["assets"].items():
        ref = prev["results"][asset]["masked"]
        old = scores["full_vs_masked"]
        for key in ("base_mae", "mae", "gain_pct"):
            equal(old[key], ref[key], "Original content comparison")
        for x, y in zip(old["ci"], ref["ci"]):
            equal(x, y, "Original interval")
        check(len(scores) == 4, "Four paired contrasts")
        errors = {}
        for base, model in [q["primary"], *q["secondary"]]:
            r = scores[model + "_vs_" + base]
            split = r["groups"]
            check(set(split) == set(groups), "News partition")
            check(0 <= r["worse_days"] <= prev["days"], "Loss days")
            for key in ("ci", "leave_one_day_range"):
                low, high = r[key]
                check(low <= r["gain_pct"] <= high, "Reported sensitivity range")
            for name, row in [("all", r), *split.items()]:
                if name != "all":
                    check((row["hours"], row["days"]) == groups[name], "Group size")
                    part = 100 * row["hours"] * (row["base_mae"] - row["mae"]) / (q["hours"] * r["base_mae"])
                    equal(part, row["contribution_pp"], "Shared full-period denominator")
                equal(gain(row["base_mae"], row["mae"]), row["gain_pct"], "Within-sample gain")
                for version, key in ((base, "base_mae"), (model, "mae")):
                    check(row[key] > 0, "Positive MAE")
                    equal(errors.setdefault((version, name), row[key]), row[key], "Same model and hours")
            for key in ("base_mae", "mae"):
                equal(fsum(g[key]*g["hours"] for g in split.values()) / q["hours"], r[key], "Pooled MAE")
            equal(fsum(g["contribution_pp"] for g in split.values()), r["gain_pct"], "Contribution sum")
        main = scores["full_one_vs_masked_one"]
        check(main["worse_days"] == 214 and main["leave_one_day_range"][1] < 0, "Content sensitivity")
        lo, hi = main["ci"]
        check(lo < 0 and (hi > 0 if asset == "Brent" else hi < 0), "Content interval")
        for key in ("full_one_vs_full", "masked_one_vs_masked"):
            lo, hi = scores[key]["ci"]
            check(hi > 0 and (lo > 0 if asset == "Brent" else lo < 0), "Flag interval")


def verify_reuse_hours(data):
    q, prev = data["reuse_hours"], data["mask_weight"]
    check(q["scope"] == "partition_of_issue_21_fixed_historical_errors", "Fixed predictions")
    check(q["coverage"] == prev["coverage"] == data["six_window"]["coverage"], "Issue 14 windows")
    check((q["first_hours"], q["reuse_only_hours"], q["first_without_recent_arrival"]) ==
          (1001, 2683, 65), "First appearances")
    check(q["first_hours"] + q["reuse_only_hours"] == q["coverage"]["hours"], "Covered hours")
    review = q["review"]
    labels = review["categories"]
    check((review["voted"], review["agreed"], review["controls"]) == (250, 242, 50), "Title samples")
    check(labels == dict(supply=75, demand=7, inventories=5, outlook=76, risk=32,
                         markets=10, other=37, disputed=8), "Reading categories")
    check(sum(labels.values()) == review["voted"] == review["agreed"] + labels["disputed"], "Agreement")
    check(set(q["assets"]) == {"Brent", "WTI"}, "Asset set")
    main = ("empty", "first_vote", "first_old_vote", "first_no_vote", "reuse_vote", "reuse_no_vote")
    sub = ("first_reported_SD", "first_disputed", "first_remaining")
    expected = {
        "Brent": [(4219,402), (178,138), (61,49), (762,363), (570,127), (2113,352), (65,57), (7,7), (106,92)],
        "WTI": [(4219,402), (184,143), (64,52), (753,361), (582,129), (2101,352), (68,60), (7,7), (109,95)],
    }

    def equal(x, y, label):
        check(isclose(x, y, rel_tol=0, abs_tol=1e-10), label)

    for asset, item in q["assets"].items():
        prior = prev["assets"][asset]["full_one_vs_masked_one"]
        denom = prior["base_mae"] * prev["hours"]
        groups, split = item["groups"], item["first_vote_split"]
        check(set(groups) == set(main) and set(split) == set(sub), "Disjoint groups and nested split")
        rows = [groups[k] for k in main] + [split[k] for k in sub]
        check([(r["n"], r["days"]) for r in rows] == expected[asset], "Hours and distinct sessions")
        for r in rows:
            check(r["base"] > 0 and r["full"] > 0, "Absolute errors")
            equal(r["base"]/r["n"], r["base_mae"], "Group baseline")
            equal(r["full"]/r["n"], r["mae"], "Group MAE")
            equal(100 * (r["base"] - r["full"]) / denom, r["pp"], "Common denominator")
        for subset, ref, hours, contribution in (
            (rows[:6], prior, prev["hours"], prior["gain_pct"]),
            (rows[:1], prior["groups"]["without_news"], 4219, prior["groups"]["without_news"]["contribution_pp"]),
            (rows[1:6], prior["groups"]["with_news"], 3684, prior["groups"]["with_news"]["contribution_pp"]),
            (rows[6:], groups["first_vote"], groups["first_vote"]["n"], groups["first_vote"]["pp"]),
        ):
            check(sum(r["n"] for r in subset) == hours, "Paired hours")
            equal(fsum(r["base"] for r in subset)/hours, ref["base_mae"], "Reference MAE")
            equal(fsum(r["full"] for r in subset)/hours, ref["mae"], "Full MAE")
            equal(fsum(r["pp"] for r in subset), contribution, "Reconciled contribution")
        check(sum(r["n"] for r in rows[1:4]) == q["first_hours"], "First-seen hours")
        check(sum(r["n"] for r in rows[4:6]) == q["reuse_only_hours"], "Reuse hours")
        share = 100 * groups["reuse_vote"]["pp"] / prior["gain_pct"]
        equal(share, item["reuse_vote_share_pct"], "Share of net additional error")
        check(round(share, 2) == {"Brent": 68.14, "WTI": 56.68}[asset], "Reported share")


def verify_decay(data):
    q, prev, split = data["decay"], data["mask_weight"], data["reuse_hours"]
    check(q["scope"] == "historical_sensitivity_on_reused_sample", "Prior sample")
    check(q["coverage"] == prev["coverage"] == split["coverage"], "Matched news coverage")
    check((q["hours"], q["folds"], q["boot"]) == (7903, 22, 4000), "Paired design")
    check(q["changed_feature"] == "net_pressure" and q["half_life_seconds"] == 3600, "Decay rule")
    check(q["age_from"] == "simulated_availability" and q["denominator"] == "directional_article_count",
          "Clock and denominator")
    check(q["primary"] == ["full_one", "decay_one"] and q["secondary"] == ["masked_one", "decay_one"],
          "Reference models")
    check(set(q["assets"]) == set(q["pressure"]) == {"Brent", "WTI"}, "Asset set")

    def equal(x, y, label):
        check(isclose(x, y, rel_tol=0, abs_tol=1e-10), label)

    for asset, scores in q["assets"].items():
        old = prev["assets"][asset]["full_one_vs_masked_one"]
        strata = split["assets"][asset]["groups"]
        p = q["pressure"][asset]
        check(p["active"] == sum(strata[k]["n"] for k in ("first_vote", "first_old_vote", "reuse_vote")),
              "Hours with votes")
        check(p["active"] + p["missing"] == q["hours"], "Pressure coverage")
        check(p["increased_abs"] + p["decreased_abs"] == p["changed"] <= p["active"], "Input changes")
        check(p["old_zero"] - p["zero_to_nonzero"] == p["new_zero"] == p["active"] - p["changed"],
              "Offsetting votes")
        check(p["sign_flip"] == 0 and p["increased_abs"] == {"Brent": 54, "WTI": 48}[asset], "Pressure size")
        check(set(scores) == {"full_one", "masked_one"}, "Two comparisons")
        equal(scores["full_one"]["mae"], scores["masked_one"]["mae"], "Same candidate MAE")
        for idx, (model, prior_key, total_key) in enumerate((("full_one", "mae", "full"),
                                                            ("masked_one", "base_mae", "base"))):
            r = scores[model]
            equal(r["base_mae"], old[prior_key], "Issue 21 reference")
            equal(gain(r["base_mae"], r["mae"]), r["gain_pct"], "Paired MAE change")
            check(r["worse_days"] == {"Brent": (204, 203), "WTI": (196, 201)}[asset][idx], "Loss days")
            lo, hi = r["ci"]
            check(lo < r["gain_pct"] < hi and (hi > 0 if idx == 0 else hi < 0), "Resampled interval")
            low, high = r["leave_one_day_range"]
            check(low <= r["gain_pct"] <= high < 0, "Omitted sessions")
            denom = q["hours"] * r["base_mae"]
            check(set(r["strata"]) == set(strata), "Six groups")
            check(set(r["groups"]) == {"with_news", "without_news"}, "Coverage strata")
            for key, g in r["groups"].items():
                ref = old["groups"][key]
                check((g["days"], g["hours"]) == (ref["days"], ref["hours"]), "Matched hours")
                equal(g["base_mae"], ref[prior_key], "Matched group baseline")
                equal(g["mae"], scores["full_one"]["groups"][key]["mae"], "Same group candidate")
                equal(gain(g["base_mae"], g["mae"]), g["gain_pct"], "Within-group change")
                equal(100 * g["hours"] * (g["base_mae"] - g["mae"]) / denom,
                      g["contribution_pp"], "Pooled denominator")
                parts = [v for k, v in r["strata"].items() if (k == "empty") == (key == "without_news")]
                check(sum(v["hours"] for v in parts) == g["hours"], "Group hours")
                equal(fsum(v["contribution_pp"] for v in parts), g["contribution_pp"], "Group contributions")
            equal(fsum(v["contribution_pp"] for v in r["strata"].values()), r["gain_pct"], "Pooled change")
            for k, v in r["strata"].items():
                ref = strata[k]
                check((v["hours"], v["days"]) == (ref["n"], ref["days"]), "Issue 22 support")
                loss = ref[total_key] - v["contribution_pp"] * denom / 100
                primary = scores["full_one"]
                ref_loss = ref["full"] - primary["strata"][k]["contribution_pp"] * primary["base_mae"] * q["hours"] / 100
                equal(loss, ref_loss, "Identical decay losses under both comparisons")
        check(scores["full_one"]["strata"]["reuse_vote"]["contribution_pp"] < 0, "Reused voting hours")


def verify_bundles(data):
    q, prev, split = data["bundles"], data["mask_weight"], data["reuse_hours"]
    check(q["scope"] == "historical_sensitivity_on_reused_sample", "Prior sample")
    check(q["coverage"] == prev["coverage"] == split["coverage"], "Matched news coverage")
    check((q["hours"], q["folds"], q["boot"]) == (7903, 22, 4000), "Paired design")
    check(q["versions"] == dict(M="masked", S="static_only", D="direction_only", F="full"), "Four versions")
    check(q["pressure"] == "equal_weight" and q["orders"] == ["MSF", "MDF"] and
          q["order_weights"] == [0.5, 0.5], "Equal-weight design")
    check(q["primary_base"] == "M" and q["secondary_base"] == "first_version_in_pair", "Denominators")
    check(q["features"] == dict(
        static=["supply_tight", "supply_ease", "demand_up", "demand_down", "risk_up", "risk_down",
                "local_exposure", "immediate", "outlook"],
        direction=["net_pressure", "opposing_evidence"]), "Feature membership")
    check(set(q["inputs"]) == set(q["assets"]) == {"Brent", "WTI"}, "Asset set")

    def equal(x, y, label):
        check(isclose(x, y, rel_tol=0, abs_tol=1e-10), label)

    def sensitivity(row, value, negative, days):
        low, high = row["ci"]
        check(low < value < high and (high < 0 if negative else low < 0 < high), "Paired interval")
        low, high = row["leave_one_day_range"]
        check(low <= value <= high < 0, "Omitted sessions")
        check(row["worse_days"] == days, "Negative sessions")

    for asset, scores in q["assets"].items():
        old = prev["assets"][asset]["full_one_vs_masked_one"]
        strata = split["assets"][asset]["groups"]
        inp = q["inputs"][asset]
        check(inp["empty"] == strata["empty"]["n"] and
              inp["static_nonzero"] + inp["static_available_all_zero"] == q["coverage"]["hours"],
              "Static availability")
        active = sum(strata[k]["n"] for k in ("first_vote", "first_old_vote", "reuse_vote"))
        check(active + inp["no_direction"] == q["hours"], "Directional availability")
        check(active == inp["balanced"] + inp["pressure_nonzero"] ==
              inp["any_direction_number_nonzero"] + inp["direction_available_both_zero"], "Directional zeros")
        check(0 <= inp["direction_available_both_zero"] <= inp["conflict_zero"] <= active, "Conflict zeros")
        mae, parts, steps = scores["mae"], scores["primary"], scores["secondary"]
        check(set(mae) == set("MSDF") and min(mae.values()) > 0, "MAE versions")
        m, s, d, f = (mae[k] for k in "MSDF")
        equal(m, old["base_mae"], "Masked issue 21 MAE")
        equal(f, old["mae"], "Full issue 21 MAE")
        equal(scores["combined"], old["gain_pct"], "Prior gain")
        equal(scores["combined"], gain(m, f), "Combined gain")
        expected = {"static": 50 * ((m - s) + (d - f)) / m,
                    "direction": 50 * ((m - d) + (s - f)) / m}
        days = {"Brent": dict(static=211, direction=209, MS=210, MD=202, SF=205, DF=207),
                "WTI": dict(static=204, direction=219, MS=203, MD=207, SF=215, DF=205)}[asset]
        check(set(parts) == set(expected), "Two feature groups")
        for key, row in parts.items():
            equal(row["pp"], expected[key], "Two-order contribution")
            sensitivity(row, row["pp"], asset == "WTI" and key == "static", days[key])
            groups = row["strata"]
            check(set(groups) == set(strata), "Six strata")
            for name, g in groups.items():
                ref = strata[name]
                check((g["hours"], g["days"]) == (ref["n"], ref["days"]), "Matched stratum")
            equal(fsum(v["pp"] for v in groups.values()), row["pp"], "Contribution across strata")
        equal(fsum(v["pp"] for v in parts.values()), scores["combined"], "Additive attribution")
        for name, ref in strata.items():
            equal(fsum(v["strata"][name]["pp"] for v in parts.values()), ref["pp"], "Issue 22 contribution")
        check(set(steps) == {"MS", "MD", "SF", "DF"}, "Four stepwise comparisons")
        for edge, row in steps.items():
            left, right = edge
            equal(row["base_mae"], mae[left], "Step baseline")
            equal(row["mae"], mae[right], "Step candidate")
            equal(row["gain_pct"], gain(mae[left], mae[right]), "Step denominator")
            sensitivity(row, row["gain_pct"], asset == "WTI" and edge in ("MS", "DF"), days[edge])
        for route in q["orders"]:
            first, last = steps[route[:2]], steps[route[1:]]
            equal(first["gain_pct"] + last["gain_pct"] * last["base_mae"] / m,
                  scores["combined"], "Common-denominator reconciliation")


def verify_local_exposure(data):
    q, prev = data["local_exposure"], data["bundles"]
    check(q["scope"] == "historical_sensitivity_on_reused_sample", "Prior sample")
    check(q["coverage"] == prev["coverage"] == dict(days=404, hours=3684, titles=2882), "News coverage")
    check((q["hours"], q["folds"], q["boot"]) == (7903, 22, 4000), "Paired design")
    check(q["feature"] == "local_exposure" and q["feature"] in prev["features"]["static"], "Single column")
    check(q["pressure"] == prev["pressure"] == "equal_weight" and
          q["mask"] == "zero_observed_keep_missing", "Unchanged direction rule and missing values")
    check(q["primary"] == "F0_to_F" and q["secondary"] == "S0_to_S" and
          q["strata_base"] == "full_sample_F0", "Restoration comparisons and denominator")
    gap = q["differences"]
    check(gap["local_exposure_only"] + gap["local_exposure_and_other"] == 680 and
          gap["local_exposure_only"] == 558 and gap["only_other_columns"] == 2 and
          680 + gap["only_other_columns"] == gap["unequal_any_column"] == 682, "Static differences")
    titles = q["titles"]
    check(set(titles) == {"Brent", "WTI", "both", "union"} and q["controls_excluded"] == 21,
          "Double reading without controls")
    expected = dict(total=279, physical_or_outlook=45, external_event=28, price_view=19,
                    market_activity=11, price_recap=169, other=6, disagreement=1)
    check(titles["union"] == expected, "Union of tagged stories")
    for k in expected:
        check(titles["Brent"][k] + titles["WTI"][k] - titles["both"][k] == expected[k], "Title overlap")
    for key, n, recaps in (("Brent", 185, 127), ("WTI", 100, 42), ("both", 6, 0), ("union", 279, 169)):
        t = titles[key]
        check(set(t) == set(expected) and min(t.values()) >= 0 and
              sum(t.values()) == 2 * t["total"] == 2 * n and t["price_recap"] == recaps, "Title counts")

    def equal(x, y, label):
        check(isclose(x, y, rel_tol=0, abs_tol=1e-10), label)

    check(set(q["assets"]) == {"Brent", "WTI"}, "Asset set")
    counts = {"Brent": [(4219, 402), (3036, 382), (432, 96), (42, 11), (174, 38)],
              "WTI": [(4219, 402), (3519, 403), (47, 32), (15, 7), (103, 22)]}
    for asset, scores in q["assets"].items():
        old = prev["assets"][asset]["mae"]
        for key, version, days in (("primary", "F", 211 if asset == "Brent" else 196),
                                   ("secondary", "S", 203 if asset == "Brent" else 200)):
            r = scores[key]
            check(r["base_mae"] > 0 and r["worse_days"] == days, "Baseline and negative sessions")
            equal(r["mae"], old[version], "Issue 24 MAE")
            equal(r["gain_pct"], gain(r["base_mae"], r["mae"]), "Restoration gain")
            lo, hi = r["ci"]
            below = asset == "WTI" and key == "secondary"
            check(lo < r["gain_pct"] < hi and (-0.002 < hi < 0 if below else lo < 0 < hi), "Paired interval")
            lo, hi = r["leave_one_day_range"]
            check(lo <= r["gain_pct"] <= hi < 0, "Omitted sessions")
        main, groups = scores["primary"], scores["strata"]
        names = ("empty", "no_local", "all_pp", "mixed", "no_pp")
        check(set(groups) == set(names) and sum(g["hours"] for g in groups.values()) == q["hours"],
              "Five disjoint groups")
        check(groups["empty"]["hours"] + q["coverage"]["hours"] == q["hours"], "Hours without news")
        for name, pair in zip(names, counts[asset]):
            g = groups[name]
            check((g["hours"], g["days"]) == pair and min(g["base_mae"], g["mae"]) > 0, "Group coverage")
            diff = g["hours"] * (g["base_mae"] - g["mae"])
            equal(g["pp"], 100 * diff / (q["hours"] * main["base_mae"]), "Full-sample F0 denominator")
        for metric in ("base_mae", "mae"):
            equal(fsum(g["hours"] * g[metric] for g in groups.values()) / q["hours"], main[metric],
                  "Reconstructed full-sample MAE")
        equal(fsum(g["pp"] for g in groups.values()), main["gain_pct"], "Primary gain across groups")
        check(groups["all_pp"]["pp"] < 0 and (asset != "WTI" or groups["no_pp"]["pp"] < groups["all_pp"]["pp"]),
              "Descriptive contributions")


def verify_eia_editions(data):
    from decimal import Decimal

    q, prev = data["eia_editions"], data["local_exposure"]
    check(q["scope"] == "historical_source_comparison" and q["added_to_training"] == 0 and
          q["first_visibility_verified"] is False, "Source review only")
    forecast, monthly, windows = q["annual"], q["monthly"], q["windows"]
    check(forecast["year"] == 2026 and forecast["issue_dates"] == ["2026-11-10", "2026-12-08"] and
          forecast["december_index_date"] == "2026-12-07" and forecast["displayed_values_only"] is True,
          "Forecast vintage and index discrepancy")
    expected = {
        "US_crude_and_lease_condensate": ("4a", "13.86", "13.87", "13.86", "13.87"),
        "world_liquids_production": ("3a", "101.7", "101.9", "101.69", "101.88"),
        "US_liquids_consumption": ("3a", "20.6", "20.6", "20.60", "20.61"),
        "world_liquids_consumption": ("3a", "102.4", "102.5", "102.38", "102.45"),
        "Brent_spot": ("2", "97.44", "96.44", "97.44", "96.44"),
        "WTI_spot": ("2", "88.29", "87", "88.29", "87.00"),
    }
    pairs = forecast["comparisons"]
    check(set(pairs) == set(expected), "Six separate annual metrics")
    check(forecast["stories_with_direction"] == {"Brent": 0, "WTI": 0}, "No direct direction votes")
    for key, row in pairs.items():
        table, x, y, a, b = expected[key]
        pages = {"4a": [40, 39], "3a": [35, 34], "2": [34, 33]}[table]
        check(row["table"] == table and row["pages"] == pages, "Archive tables and pages")
        check(row["unit"] == ("USD/bbl" if table == "2" else "million bbl/d"), "Units")
        check(row["news_prior_inferred"] == (key == "US_liquids_consumption"), "Unchanged prior")
        for side, prior, current in (("news", x, y), ("archive", a, b)):
            before, after, change = row[side]
            check(before == prior and after == current, "Displayed pair")
            check(Decimal(after) - Decimal(before) == Decimal(change), "Edition difference")
    matched = sum(Decimal(r["news"][2]) == Decimal(r["archive"][2]) for r in pairs.values())
    check(matched == forecast["matched_changes"] == 3, "Matching changes")
    u, v, diff = map(Decimal, pairs["US_liquids_consumption"]["archive"])
    check(diff * 1_000_000 == 10_000 and round(u, 1) == round(v, 1) == Decimal("20.6"),
          "One-decimal illustration only")
    check(monthly["unit"] == "thousand bbl/d" and monthly["measure"] == "US_crude_and_lease_condensate" and
          monthly["evidence"] == "contemporaneous_cross_check" and monthly["complete_first_editions"] is False,
          "Monthly scope")
    levels = {"2025-09-30": ("2025-06", "2025-07", 13580, 13533, 13642),
              "2025-12-31": ("2025-09", "2025-10", 13844, 13839, 13870)}
    check(set(monthly["rows"]) == set(levels), "Two monthly comparisons")
    for date, r in monthly["rows"].items():
        check((r["prior_month"], r["current_month"], r["prior_earlier"], r["prior_updated"], r["current"])
              == levels[date], "Matched months")
        check(r["revision"] == r["prior_updated"] - r["prior_earlier"], "Same month across releases")
        check(r["month_change"] == r["current"] - r["prior_updated"], "Adjacent months in one release")
    check(windows["asset"] == "WTI" and windows["selection"] == "local_exposure_and_EIA_mention" and
          windows["date_basis"] == "publication_UTC", "WTI subset only")
    check(windows["local_stories"] == prev["titles"]["WTI"]["total"] == 100 and
          windows["hours"] == prev["hours"] == 7903 and windows["coverage"] == prev["coverage"] and
          windows["coverage"]["titles"] == 2882, "Historical sample")
    by_date, total = windows["by_date"], windows["total"]
    counts = {"2025-09-30": (2, 8, 4, 1, 3, 0, 1), "2025-12-31": (14, 26, 2, 2, 0, 1, 1),
              "2026-12-08": (11, 33, 3, 1, 2, 0, 1)}
    columns = ("stories", "appearances", "hours", "first_hours", "reuse_only_hours", "mixed_hours", "days")
    check(set(by_date) == set(counts) and set(total) == set(columns), "Three selected dates")
    for date, row in by_date.items():
        check(set(row) == set(columns) and tuple(row[k] for k in columns) == counts[date], "Daily counts")
        check(row["first_hours"] + row["reuse_only_hours"] == row["hours"] and
              0 <= row["mixed_hours"] <= row["first_hours"] <= row["stories"] <= row["appearances"],
              "First and reused appearances")
    check(tuple(total[k] for k in columns) == (27, 67, 9, 4, 5, 1, 3), "Full selection")
    check(all(sum(day[k] for day in by_date.values()) == total[k] for k in columns),
          "Disjoint windows on selected dates")
    check(len(pairs) <= by_date["2026-12-08"]["stories"] and total["stories"] <= windows["local_stories"],
          "Nested story counts")


def verify_cross_direction(data):
    q, prev = data["cross_direction"], data["local_exposure"]
    check(q["scope"] == prev["scope"] and q["deployment"] is False, "Reused historical sample only")
    for k in ("coverage", "hours", "folds", "boot", "pressure"):
        check(q[k] == prev[k], "Same design as issue 25")
    check(q["window_hours"] == 6 and q["interval"] == [0.025, 0.975] and q["unit"] == "session",
          "Six-hour features and paired sessions")
    fields = ["n_votes", "n_signed", "eligible", "cross"]
    check(q["added_to_F"] == {"B": fields[:3], "C": fields}, "Nested direction features")
    check(q["primary"] == "B_to_C" and q["secondary"] == ["F_to_B", "F_to_C"] and
          q["strata_base"] == "full_sample_B", "Conditional and joint comparisons")

    def equal(x, y, label):
        check(isclose(x, y, rel_tol=0, abs_tol=1e-10), label)

    check(q["support_counts"] == "pooled_asset_hours_eligible_then_cross" and
          len(q["support"]) == q["folds"] == 22, "Support by fold")
    total = [0, 0]
    for i, fold in enumerate(q["support"]):
        year, month = divmod(i + 2, 12)
        check(fold["month"] == f"{2025 + year}-{month + 1:02d}", "Monthly tests")
        check(fold["train"] == total and fold["kept"] == [True, True, i > 0, i > 0],
              "Constant indicator columns removed only in first fold")
        eligible, cross = fold["test"]
        check(0 <= cross <= eligible and (i != 0 or cross == eligible == 8), "Test support")
        total = [total[0] + eligible, total[1] + cross]

    expected = {"Brent": [(7671, 404), (136, 26), (96, 21)], "WTI": [(7681, 404), (124, 24), (98, 22)]}
    check(set(q["assets"]) == set(expected), "Paired oils")
    for asset, scores in q["assets"].items():
        bc, fb, fc = (scores[k] for k in ("B_to_C", "F_to_B", "F_to_C"))
        days = (193, 224, 229) if asset == "Brent" else (206, 217, 225)
        n = q["hours"]
        equal(fb["base_mae"], prev["assets"][asset]["primary"]["mae"], "Prior full model F")
        equal(fb["base_mae"], fc["base_mae"], "Common F")
        equal(fb["mae"], bc["base_mae"], "Common B")
        equal(fc["mae"], bc["mae"], "Common C")
        for r, worse in zip((bc, fb, fc), days):
            check(0 < r["base_mae"] < r["mae"] and r["worse_days"] == worse, "MAE and worse sessions")
            equal(r["denominator"], n * r["base_mae"], "Baseline total absolute error")
            equal(r["numerator"], n * (r["base_mae"] - r["mae"]), "Difference in total error")
            equal(r["gain_pct"], gain(r["base_mae"], r["mae"]), "Full-period improvement")
            lo, hi = r["ci"]
            check(lo < r["gain_pct"] < hi and (hi < 0 if r is bc else hi > 0), "Interval vs zero")
            lo, hi = r["leave_one_day_range"]
            check(lo <= r["gain_pct"] <= hi < 0, "Omitted sessions")
        equal(scores["B_to_C_on_F_pp"], 100 * bc["numerator"] / fb["denominator"], "Rebase to F")
        equal(fc["gain_pct"], fb["gain_pct"] + scores["B_to_C_on_F_pp"], "Joint gain on F")
        groups = bc["groups"]
        names = ("insufficient", "same", "cross")
        check(set(groups) == set(names) and sum(g["hours"] for g in groups.values()) == n, "Partition")
        for name, pair in zip(names, expected[asset]):
            g = groups[name]
            check((g["hours"], g["days"]) == pair and 0 < g["base_mae"] < g["mae"], "Group hours and MAEs")
            equal(g["numerator"], g["hours"] * (g["base_mae"] - g["mae"]), "Group loss difference")
            equal(g["contribution_pp"], 100 * g["numerator"] / bc["denominator"], "Full B denominator")
        for k in ("base_mae", "mae"):
            equal(fsum(g["hours"] * g[k] for g in groups.values()) / n, bc[k], "Grouped MAE")
        equal(fsum(g["contribution_pp"] for g in groups.values()), bc["gain_pct"], "Grouped gain")
        check(groups["cross"]["contribution_pp"] < bc["gain_pct"] / 2, "Over half of net deterioration")
        active = scores["active_hours"]
        check(active["n_votes"] == n - data["bundles"]["inputs"][asset]["no_direction"] and
              active["n_votes"] >= active["n_signed"] >= active["eligible"] and
              active["eligible"] == groups["same"]["hours"] + groups["cross"]["hours"] and
              active["cross"] == groups["cross"]["hours"], "Hours with votes and nonzero scores")
    check(total == [sum(a["active_hours"][k] for a in q["assets"].values()) for k in fields[2:]],
          "Fold support matches groups")


def verify_forecast_revisions(data):
    q = data["forecast_revisions"]
    check(q["scope"] == "historical_title_audit" and q["added_to_training"] == q["new_live_hours"] == 0
          and all(q[k] is False for k in ("first_visibility_verified", "report_backfill", "deployment")),
          "Historical audit only")
    labels = q["categories"]
    check(labels == dict(up=3, down=1, held=1, direction_only=41, level_only=1, other=27, unknown=0, disputed=2)
          and sum(labels.values()) == q["titles"] == data["reuse_hours"]["review"]["categories"]["outlook"],
          "Issue 22 outlook titles")
    check(q["unit"] == "10000_bbl_per_day" and q["values"] == ["prior", "current", "current_minus_prior"],
          "Comparable daily units")
    cases = q["cases"]
    check(len(cases) == sum(labels[k] for k in ("up", "down", "held")) == 5, "Revision cases")
    for direction in ("up", "down", "held"):
        check(sum(c["revision"] == direction for c in cases) == labels[direction], "Revision directions")
    expected = [
        ("IEA", 2025, "2025-07", "2025-08", 70, 68, 0),
        ("IEA", 2025, "2025-11", "2025-12", 79, 83, 2),
        ("IEA", 2026, "2025-11", "2025-12", 77, 86, 2),
        ("OPEC", 2026, "2025-12", "2026-01", 138, 138, 1),
        ("IEA", 2026, "2025-08", "2025-09", 298, 333, 0)]
    for i, (row, (agency, year, m, n, x, y, count)) in enumerate(zip(cases, expected)):
        check((row["agency"], row["year"], row["editions"]) == (agency, year, [m, n]), "Edition pair")
        check(row["report"] == [x, y, y-x] and row["revision"] == ("up" if y>x else "down" if y<x else "held"),
              "Displayed report difference")
        check(row["title"] == [x if count==2 else None, y if count else None, y-x if count==2 else None],
              "Missing values stay missing even on a hold")
        check((row["metric"], row["vote"]) == (("demand_growth", "demand_up") if i<4 else ("surplus", "supply_ease")),
              "Historical votes on both oils")
    balances = q["iea_2026_supply_minus_demand"]
    check(balances == [[10742,10444],[10790,10457]] and [s-d for s,d in balances] == cases[-1]["report"][:2],
          "Implied annual surplus by edition")
    check(q["hours_per_asset"] == data["cross_direction"]["hours"] == 7903, "Same prediction clock")
    groups = q["per_asset"]
    for k, count, sessions, overlap in (("all",5,4,6), ("demand",4,3,6), ("surplus",1,1,0), ("comparable",2,1,6)):
        g = groups[k]
        check(g["articles"] == count and g["first_hours"] == g["sessions"] == sessions
              and g["hours_with_multiple_selected"] == overlap and g["article_hours"] == 6*count
              and g["unique_hours"] == g["first_hours"] + g["repeat_only_hours"] == 6*count-overlap,
              "Per-oil title and hour counts")
    check(groups["comparable"]["unique_hours"] == q["paired_hours_with_other_risk_up"] == 6,
          "One monthly report in six shared windows")
    a = q["archive"]
    check(a["archives"] == 7 and a["rows"] == 4033 and a["candidates"] == 16 and a["overlap"] == 6
          and a["candidates"] - a["overlap"] == a["additional"] == 10, "Archive screen")
    check((a["outside_scope"], a["up"], a["mixed_years"]) == (8,1,1) and a["mixed_abstained"] is True
          and a["accepted"] == a["up"] and (a["numeric_yes"], a["numeric_no"], a["numeric_disputed"]) == (2,7,1),
          "Class and numeric agreement scored separately")
    e = q["eia"]
    check(e["year"] == 2025 and e["editions"] == ["2025-02","2025-03"] and e["same_scope"] is False
          and e["title_crude_growth"] == [130,139,139-130], "Title scope")
    pairs = e["report_liquids_2025_minus_2024"]
    old, new = [a-b for a,b in pairs]
    check(pairs == [[10414,10277],[10413,10286]] and e["report_liquids_growth"] == [old,new,new-old]
          and new-old == -10, "Separate petroleum and other liquids comparison")


def verify_opec_editions(data):
    from decimal import Decimal as D, ROUND_HALF_UP

    q = data["opec_editions"]
    c = q["counts"]
    check(q["scope"] == "OPEC_MOMR_2026_world_oil_demand" and q["unit"] == "million_bbl_per_day"
          and q["fields"] == ["2025", "2026", "2027", "2026/25", "2027/26"]
          and c["verified_first_release_times"] == c["model_inputs_added"] == 0, "OPEC archive scope")
    check(q["excel_decimals"] == 1 and q["comparison_decimals"] == 2, "Annex display and comparison precision")
    months, fields = c["calendar_months"], len(q["fields"])
    check(months == 12 and q["pdf_unchecked"] == [12] and q["web_single_read"] == [11], "Source coverage")
    check(c["matched_pdf_fields"] == fields * (months - len(q["pdf_unchecked"])) == 55
          and q["matched_table_11_2_fields"] == fields * (months - 1) == 55, "Different 11-month windows")
    june = q["june"]
    check(june["pdf"] == ["105.16", "106.13", "107.86", "0.97", "1.73"]
          and june["web"] == ["105.16", "106.26", "107.87", "1.10", "1.61"], "June formats")
    conflicts = [i for i, (a, b) in enumerate(zip(june["pdf"], june["web"])) if a != b]
    check(conflicts == [1,2,3,4] and c["web_fields"] == months * fields == 60
          and c["matched_web_fields"] == c["web_fields"] - len(conflicts) == 56, "Field agreement")
    years = (2026, 2027)
    adjacent = q["adjacent_growth"]
    check(adjacent == dict(may=["1.17", "1.54"], july=["0.78", "1.94"]), "Shared May and July anchors")
    check(c["adjacent_months"] == months - 1 and c["year_comparisons"] == (months-1) * len(years) == 22,
          "Adjacent issues by target year")
    withheld = []
    for end in range(2, months + 1):
        if 6 not in (end - 1, end):
            continue
        for i, year in enumerate(years):
            a, b = [D(adjacent[m][i]) for m in ("may", "july")]
            x, y = [D(june[k][i+3]) for k in ("pdf", "web")]
            annex, web = (x-a, y-a) if end == 6 else (b-x, b-y)
            withheld.append(dict(start=end-1, end=end, year=year, annex=str(annex), web=str(web),
                                 web_minus_annex_bpd=int((web-annex)*1_000_000)))
    check(q["withheld"] == withheld and c["withheld_year_comparisons"] == len(withheld) == 4
          and c["year_comparisons"]-len(withheld) == 18, "Both sides of the June conflict")
    check([r["web_minus_annex_bpd"] for r in withheld] == [130000, -120000, -130000, 120000]
          and [100*D(withheld[0][k]) for k in ("annex", "web")] == [-20, -7], "Growth revisions by source")
    july = [D(r["annex"]).quantize(D("0.1"), rounding=ROUND_HALF_UP) for r in withheld if r["end"] == 7]
    check(list(map(str, july)) == q["july_table_11_2_growth_changes"] == ["-0.2", "0.2"], "July Table 11-2")
    cases = q["rounding_exceptions"]
    check(c["annual_checks"] == months * len(years) == 24 and c["changed_by_rounding"] == len(cases) == 5,
          "Rounding order counts")
    gaps = []
    for r in cases:
        diff = D(r["target"]) - D(r["base"]) - D(r["growth"])
        check(diff == D(r["difference_minus_growth"]), "Rounded levels minus printed growth")
        gaps.append((r["month"], r["year"], int(diff*100)))
    check(gaps == [(2,2026,1), (9,2027,-1), (10,2027,1), (11,2027,1), (12,2027,1)]
          and [cases[0][k] for k in ("target","base","growth")] == ["106.52","105.13","1.38"],
          "Five one-unit discrepancies in ten thousand barrels per day")
    levels = q["april_may_levels"]
    a, b = map(D, levels["april"])
    x, y = map(D, levels["may"])
    check(round(b,2) == round(y,2) == D("107.87") and round(b-a,2) == D("1.34")
          and round(y-x,2) == D(adjacent["may"][1]), "Published levels and growth")
    check(D(levels["change_2026"]) == x-a == D("-0.19948213869043")
          and D(levels["change_2027"]) == y-b == D("0.0004685462411")
          and D(levels["growth_change"]) == (y-x)-(b-a) == (y-b)-(x-a)
          and round((y-b)*1_000_000) == 469 and round((x-a)*1_000_000) == -199482
          and round(D(levels["growth_change"])*1_000_000) == 199951, "Base-year contribution to April-May revision")


def verify_gold_clock(data):
    q, old = data["gold_clock"], data["daily"]
    c = q["counts"]
    check(q["first"] == old["first_test"] == "2023-01-03" and q["last"] == "2026-12-10"
          and old["last_target"] == data["through"] == "2026-12-11", "Daily window")
    check(q["model"] == "single_ridge" and q["alpha"] == 48 and q["clip_z"] == 6
          and q["first_train_n"] == 250 and q["cutoff"] == "09:00 America/New_York"
          and q["prior_sessions"] == 6 and q["max_gap_days"] == 4 and q["rate_lag_days"] == [7, 12],
          "Training and prior information")
    check(q["bootstrap"] == dict(unit="month", paired=True, draws=4000, seed=42), "Paired month resampling")
    check(c["candidates"] == 991 and c["incomplete_history"] == 54
          and c["forecasts"] == c["candidates"] - c["incomplete_history"] == 937, "Prior history eligibility")
    check(c["missing_current"] == c["missing_next"] == 9
          and c["forecasts"] - c["missing_current"] - c["missing_next"] == c["original_dates"] == old["test_n"] == 919,
          "Seven-market coverage")
    check(q["changed_first_day_original_then_new"] == [["2025-11-12", "2025-11-03"], ["2026-04-14", "2026-04-01"],
                                                      ["2026-07-14", "2026-07-01"]], "Earlier training dates")
    months = q["monthly"]
    check(q["monthly_columns"] == ["month", "forecasts", "original_dates"] and q["loss_order"] == ["own", "joint"]
          and len(months) == old["test_months"] == 48 and [r[0] for r in months] ==
          [f"{y}-{m:02}" for y in range(2023, 2027) for m in range(1, 13)], "Ordered months")
    check(sum(r[1] for r in months) == c["forecasts"] and sum(r[2] for r in months) == c["original_dates"],
          "Monthly forecast counts")
    # Published relative gains and percentile endpoints, rounded to six places.
    expected = {
        "GC=F": (923, [-0.327454, -0.966937, 0.253035], [-0.333161, -0.977218, 0.249916]),
        "GLD": (933, [-0.344164, -0.948988, 0.222534], [-0.282474, -0.890487, 0.271767]),
        "BZ=F": (923, [-0.240417, -0.944183, 0.543687], [-0.240151, -0.948014, 0.557537]),
        "CL=F": (923, [-0.029204, -0.861244, 0.853611], [-0.016485, -0.851608, 0.870646]),
    }
    check(expected.keys() == q["targets"].keys() == old["targets"].keys(), "Same daily targets")
    for asset, (n, full, common) in expected.items():
        item = q["targets"][asset]
        counts = item["scored_by_month"]
        check(len(counts) == len(months) and sum(counts) == n == c["forecasts"] - item["unavailable"]
              and all(0 < row[2] <= k <= row[1] for k, row in zip(counts, months)), "Target availability")
        for key, size, ref in [("assessable", n, full), ("paired", old["test_n"], common)]:
            row = item[key]
            totals = row["monthly_abs_sums_pp"]
            check(len(totals) == len(months) and row["n"] == size and all(a > 0 and b > 0 for a,b in totals),
                  "Monthly loss coverage")
            a, b = [fsum(v[j] for v in totals) for j in (0, 1)]
            check(isclose(a / size, row["own_mae_pp"], rel_tol=1e-11)
                  and isclose(b / size, row["joint_mae_pp"], rel_tol=1e-11)
                  and isclose(gain(a, b), row["gain_pct"], abs_tol=1e-10)
                  and sum(x > y for x,y in totals) == row["better_months"], "Daily MAE, gain and monthly wins")
            lo, hi = row["paired_month_95_pct"]
            check(lo < row["gain_pct"] < 0 < hi and [round(x, 6) for x in (row["gain_pct"], lo, hi)] == ref,
                  "Gain and paired month interval")
        for i, count in enumerate(counts):
            larger = item["assessable"]["monthly_abs_sums_pp"][i]
            smaller = item["paired"]["monthly_abs_sums_pp"][i]
            check(larger == smaller if count == months[i][2] else all(x >= y for x,y in zip(larger, smaller)),
                  "Same forecasts on common dates")


def verify_score_review(data):
    q = data["score_review"]
    prior = data["pressure_review"]["direction_review"]
    check((q["articles"], q["sentences"], q["checks"]) == (38, 57, 62) ==
          (prior["articles"], prior["sentences"], prior["checks"]), "Reused text population")
    check(q["new_stories"] == 0 and not q["returns_used"] and not q["production_changed"], "Scope")
    groups = q["votes"]
    total = groups["all"]
    check(set(groups) == set(prior["by_channel"]) | {"all"}, "Trigger channels")
    for name, old in prior["by_channel"].items():
        row = groups[name]
        check((row["checks"], row["previous"]) == (old["checks"], old["supported"]), "Prior triggers")
        check(row["broad"] == row["retained"] + row["none"] + row["unresolved"] <= row["checks"],
              "Nested evidence")
        check(row["previous_and_strict"] == row["strict"] == row["retained"] <= row["previous"],
              "Same directions retained")
        check(0 <= row["mixed"] <= row["broad"], "Mixed directions")
    for key, n in total.items():
        check(n == sum(groups[name][key] for name in prior["by_channel"]), "Direction totals")
    check(total["previous"] == 9 and total["broad"] == 28 and total["strict"] == 5 and
          total["none"] == 22 and total["unresolved"] == q["strict_unresolved"] == 1, "Definition split")
    check(total["broad"] - total["mixed"] == q["single_direction_only"] == 25 and
          q["broad_including_discordant"] == total["broad"] + 2, "Two-sided labels")
    expected = {"broad_supply": 53, "broad_risk": 52, "strict_supply": 56, "strict_risk": 56}
    check(set(q["agreement"]) == set(expected), "Axes")
    for k, count in expected.items():
        row = q["agreement"][k]
        check(sum(row["cells"].values()) == row["n"] == q["sentences"], "Sentence totals")
        check(sum(n for key, n in row["cells"].items() if len(set(key.split("|"))) == 1)
              == row["agree"] == count, "Exact agreement")
        if k.startswith("strict"):
            check(row["cells"]["none|none"] == 50, "Shared absence")


def verify_fixed_session(data):
    q = data["fixed_session"]
    n = q["settled_pairs"]
    check(q["day"] == "2026-12-15" and q["start_utc"] == [10, 21] and
          n == 12 and q["sessions"] == 1 and q["training_sessions"] == 14 and
          q["training_rows"] == 2*q["training_pairs"] == 496, "Fixed session population")
    check(q["coverage"] == {"partial": n, "both_polled": 0} and
          q["columns"] == {"market": 7, "volume": 9, "age": 12, "full": 23}, "Coverage and layers")
    check(q["references_per_asset"] == 305 and q["unique_stories"] == 67 and
          q["repeated_stories"] == 60 and q["selected_stories"] == q["rows_with_news"] == 0 and
          q["content_columns_missing_per_row"] == 11 and q["age_columns_missing_per_row"] == 3 and
          q["live_rules_changed"] is False, "Unobserved news values")
    check(set(q["assets"]) == {"Brent", "WTI"} and q["predictions"] == 2*4*4*n, "Fixed predictions")
    for oil, asset in q["assets"].items():
        check(set(asset["models"]) == {"ridge", "forest", "xgb", "hgb"} and asset["zero_mae_pp"] > 0,
              "Model set")
        for model, result in asset["models"].items():
            v, delta = result["mae_pp"], result["delta_pp"]
            check(set(v) == set(q["columns"]) and all(x >= 0 for x in v.values()), "MAE values")
            for key, i, j in (("content","age","full"), ("counts","market","volume"),
                              ("age","volume","age"), ("all_news","market","full")):
                check(isclose(delta[key], v[i]-v[j], abs_tol=1e-12), "Matched MAE difference")
            wins, ties, losses = result["wins_ties_losses"]
            check(wins+ties+losses == n and 0 <= result["equal_predictions"] <= ties, "Paired hours")
            lo, hi = result["omit_range_pp"]
            flips = result["omit_one_sign_changes"]
            check(lo-1e-12 <= delta["content"] <= hi+1e-12 and 0 <= flips <= n and
                  (lo < 0 < hi) == (flips > 0), "Leave-one-hour sensitivity")
            if model == "xgb":
                check(ties == n == result["equal_predictions"] and delta["content"] == 0, "Identical XGB")
    check(q["assets"]["WTI"]["models"]["forest"]["delta_pp"]["content"] < 0 <
          q["assets"]["WTI"]["models"]["hgb"]["delta_pp"]["content"], "Opposite signs")


def verify_supply_editions(data):
    q = data["supply_editions"]
    check((q["year"], q["issues"], q["countries"], q["excluded"]) == (2026, 12, 3, 3), "Issue coverage")
    check(q["price_test"] is False and q["unmatched_issue"] == "2026-03", "Scope")
    stats = q["stats"]
    countries = ["Saudi Arabia", "Kazakhstan", "Russia"]
    for row in list(stats.values()) + [q["pdf_check"]]:
        check(row["same"] + row["opposite"] + row["zero"] == row["n"], "Direction counts")
    for field in ("same", "opposite", "zero", "n"):
        check(sum(stats[c][field] for c in countries) == stats["all"][field], "Country totals")
    check([stats[c]["opposite"] for c in countries] == [3, 4, 3], "Opposite by country")
    check(stats["all"]["n"] + q["excluded"] == q["issues"] * q["countries"] == q["pdf_check"]["n"], "Denominators")
    check(stats["all"]["opposite"] == q["pdf_check"]["opposite"] == 10, "PDF sensitivity")
    check(q["rounding_bounds_kbd"] == {"OPEC": 1, "IEA": 10} and q["rounding_differences"] == 7, "Rounding")
    check((stats["stable"]["n"], stats["stable"]["opposite"]) == (32, 9), "Precision sensitivity")
    check((stats["direct"]["n"], stats["direct"]["opposite"]) == (9, 2), "Saudi footnotes")
    for label, field, target in (("matched", "n", 63), ("reversed", "opposite", 3), ("to_zero", "new_zero", 1)):
        check(sum(stats[k][field] for k in ("OPEC", "IEA")) == q["cross_issue"][label] == target, "Adjacent editions")


def verify_company_automation(data):
    q = data["company_automation"]
    check(q["through"] == "2026-12-15" and q["historical_only"] is True, "Replay dates")
    check(q["positions_used_for_fit"] is False and q["news_used_for_fit"] is False, "Predictors")
    for oil, code, weeks, net, oi, net_ex, n, pct, interval in [
            ("Brent", "06765T", 77, 0.125, -0.055, 0.141, 8057, 0.256, [0.000142, 0.001504]),
            ("WTI", "067651", 75, 0.207, 0.011, 0.140, 8077, -0.032, [-0.000405, 0.000255])]:
        w = q["weekly"][oil]
        check((w["code"], w["start"], w["end"]) == (code, "2024-12-10", "2026-12-08"), "Report coverage")
        main, ex = w["exclude_roll_day"], w["exclude_roll_week"]
        check(w["n"] == main["n"] == 94 and ex["n"] == weeks, "Matched weeks")
        check((round(main["abs_net_share_rho"], 3), round(main["oi_change_rho"], 3),
               round(ex["abs_net_share_rho"], 3)) == (net, oi, net_ex), "Weekly correlations")
        v = q["volume"][oil]
        check(v["test_n"] == n and v["test_months"] == 21 and v["last_test_utc"][:10] == q["through"], "Volume sample")
        base, candidate = v["base_mae_pp"], v["volume_mae_pp"]
        check(isclose(base - candidate, v["gain_pp"]) and isclose(gain(base, candidate), v["gain_pct"]), "Volume MAE")
        check(round(v["gain_pct"], 3) == pct and [round(x, 6) for x in v["ci95_pp"]] == interval, "Paired days")
    m = q["matched"]
    check(m["common_n"] == m["first_train_n"] + m["test_n"] == 73 and m["test_n"] == 45, "Common hours")
    check(m["common_days"] == m["first_train_days"] + m["test_days"] == 19 and m["test_days"] == 12, "Common days")
    check((m["first_test_utc"][:10], m["last_test_utc"][:10]) == ("2026-11-27", q["through"]), "Common window")
    a = m["assets"]
    oils = ("BZ=F", "CL=F")
    stocks = set(a).difference(oils)
    panel = q["stock_crude_vs_base"]
    check(len(panel) == 24 and len(stocks) == 18 and stocks <= set(panel), "Company universe")
    check(sum(v["n"] for v in panel.values()) == q["stock_hours"] == 34461, "Company hours")
    for v in panel.values():
        verify_mae(v)
    check([k for k, v in panel.items() if v["gain_pct"] > 0] == ["PAA"] and round(panel["PAA"]["gain_pct"], 3) == 0.132, "Crude driver")
    for v in a.values():
        check(isclose(gain(v["zero_mae_pp"], v["mae_pp"]), v["gain_pct"]), "Zero baseline")
    check([round(a[o]["mae_pp"], 4) for o in oils] == [0.3896, 0.3305], "MAE benchmarks")
    lower = lambda key: {s for s in stocks if all(a[s][key] < a[o][key] for o in oils)}
    check(len(lower("mae_pp")) == m["lower_mae_both"] == 11, "Absolute error")
    check(lower("nmae") == {"MPC"} and m["lower_nmae_both"] == 1, "Scaled error")
    check(sum(all(a[s]["gain_pct"] > a[o]["gain_pct"] for o in oils) for s in stocks)
          == m["higher_gain_both"] == 4, "Improvement over zero")


def verify_rss_increment(data):
    from datetime import datetime, timedelta

    q = data["rss_increment"]
    check(q["replay_only"] is True, "RSS scope")
    fields = ("retained", "matched_titles", "paired_hours", "sessions", "active", "settled_forward")
    for group, target in [("before", (51, 24, 20, 1, 0, 23)), ("after", (77, 50, 39, 2, 1, 23))]:
        check(tuple(q[group][k] for k in fields) == target, "RSS sample")
    check(q["before"]["paired_hours"] == q["shared_hours"] and
          q["shared_hours"] + q["added_hours"] == q["after"]["paired_hours"], "Nested hours")
    check((q["changed_hours"], q["added_active"], q["window_titles"]) == (1, 0, [4, 5]), "Only one revised window")
    times = q["clock_utc"]
    keys = ("published", "upstream_first_seen", "replay_available", "cutoff", "target", "local_fetch")
    check([times[k] for k in keys] == ["2026-12-14T15:06:52Z", "2026-12-14T20:11:19Z",
           "2026-12-14T20:26:19Z", "2026-12-14T20:45:00Z", "2026-12-14T21:00:00Z",
           "2026-12-16T09:56:16Z"], "RSS timing")
    pub, seen, available, cut, start, fetched = [datetime.fromisoformat(times[k].replace("Z", "+00:00")) for k in keys]
    check(available - seen == start - cut == timedelta(minutes=15), "RSS delays")
    check(cut - timedelta(hours=6) < pub <= seen < available <= cut < start < fetched, "RSS retrospective match")
    for oil, base, candidate, pct in [("Brent", 0.349294, 0.347289, 0.574), ("WTI", 0.291829, 0.290684, 0.392)]:
        rows = q["results"][oil]
        all_hours = rows["all_hours"]
        for key, n in [("previous", 20), ("repeated", 20), ("added", 19), ("all_hours", 39), ("without_active", 38)]:
            v = rows[key]
            check(v["n"] == n and min(v["baseline_mae"], v["candidate_mae"]) > 0, "RSS denominator")
            verify_mae(v)
            if key in ("previous", "added", "without_active"):
                check(v["baseline_mae"] == v["candidate_mae"] and v["gain_pct"] == 0, "RSS unchanged predictions")
        check(rows["previous"]["baseline_mae"] == rows["repeated"]["baseline_mae"], "Shared control")
        for metric in ("baseline_mae", "candidate_mae"):
            total = fsum(rows[key][metric] * rows[key]["n"] for key in ("repeated", "added"))
            check(isclose(total, all_hours[metric] * all_hours["n"]), "Weighted RSS MAE")
        check((round(all_hours["baseline_mae"], 6), round(all_hours["candidate_mae"], 6),
               round(all_hours["gain_pct"], 3)) == (base, candidate, pct), "RSS gate gain")


def verify(data):
    if "rss_increment" in data or data["edition"] == "2026-12-16 · 35":
        verify_rss_increment(data)
    if "company_automation" in data or data["edition"] == "2026-12-16 · 34":
        verify_company_automation(data)
    if "supply_editions" in data or data["edition"] == "2026-12-15 · 33":
        verify_supply_editions(data)
    if "fixed_session" in data or data["edition"] == "2026-12-15 · 32":
        verify_fixed_session(data)
    if "score_review" in data or data["edition"] == "2026-12-15 · 31":
        verify_score_review(data)
    if "gold_clock" in data or data["edition"] == "2026-12-15 · 30":
        verify_gold_clock(data)
    if "opec_editions" in data or data["edition"] == "2026-12-15 · 29":
        verify_opec_editions(data)
    if "forecast_revisions" in data or data["edition"] == "2026-12-15 · 28":
        verify_forecast_revisions(data)
    if "cross_direction" in data or data["edition"] == "2026-12-15 · 27":
        verify_cross_direction(data)
    if "eia_editions" in data or data["edition"] == "2026-12-15 · 26":
        verify_eia_editions(data)
    if "local_exposure" in data or data["edition"] == "2026-12-15 · 25":
        verify_local_exposure(data)
    if "bundles" in data or data["edition"] == "2026-12-15 · 24":
        verify_bundles(data)
    if "decay" in data or data["edition"] == "2026-12-15 · 23":
        verify_decay(data)
    if "reuse_hours" in data or data["edition"] == "2026-12-15 · 22":
        verify_reuse_hours(data)
    if "mask_weight" in data or data["edition"] == "2026-12-15 · 21":
        verify_mask_weight(data)
    if "supply_qualifiers" in data or data["edition"] == "2026-12-15 · 20":
        verify_qualifiers(data)
    if "static_denominator" in data or data["edition"] == "2026-12-15 · 19":
        verify_denominator(data)
    if "pressure_review" in data or data["edition"] == "2026-12-15 · 18":
        verify_pressure(data)
    if "tree_study" in data or data["edition"] == "2026-12-14 · 17":
        check_tree_study(data)
    if "forward_reuse" in data or data["edition"] == "2026-12-14 · 16":
        check_forward_reuse(data)
    if "weekly_positions" in data or data["edition"] == "2026-12-14 · 15":
        check_weekly_positions(data)
        check("six_window" in data and "field_trial" in data, "Prior reports")
    if "six_window" in data or data["edition"] == "2026-12-14 · 14":
        check_six_window(data)
        check_field_trial(data)
    if "field_trial" in data or data["edition"] == "2026-12-14 · 13":
        check_field_trial(data)
    if 'risk' in data or data['edition']=='2026-12-14 · 12':
        check_risk_values(data)
    check_scenario(data)
    check_refinery(data)
    check_second(data["wire_terminal"], data["second_supplement"], data["dec_supplement"], december=True)
    check_second(data["wire_terminal"], data["gap_supplement"], data["second_supplement"])
    check_supplement(data["wire_terminal"], data["gap_supplement"], data["arrival_control"])
    check_terminal(data["wire_terminal"])
    check_world(data["bbc_world"])
    hourly=data['hourly_sources']
    keys=hourly['monthly_columns']
    for asset, study in hourly['assets'].items():
        s=study['strata']
        check(sum(v['n'] for v in s.values())==hourly['hours'],'Partition coverage')
        check(s['both']['n']+s['added']['n']==hourly['coverage']['both']['hours']==study['on_news']['n'],'Wire subset')
        check(s['both']['n']+s['old']['n']==hourly['coverage']['prior']['hours'],'Prior subset')
        for keys2,metric in [(list(s),'increment'),(['both','added'],'on_news')]:
            base=fsum(s[k]['base'] for k in keys2)
            new=fsum(s[k]['new'] for k in keys2)
            check(isclose(gain(base,new),study[metric]['gain_pct'],abs_tol=1e-8),'Exposure partition')
        for v in s.values():
            check(isclose(gain(v['base'],v['new']),v['gain'],abs_tol=1e-8),'Stratum change')
        check(isclose(fsum(v['contribution'] for v in s.values()),study['increment']['gain_pct'],abs_tol=1e-8),'Contributions')
        f=hourly['forward_example'][asset]
        q=hourly['second_window'][asset]
        check(q['available_6h']==q['recent']+q['old']+q['unknown'],'Second window clock counts')
        check(q['strict_recent']==q['recent']-q['whole_recent']>=0,'Conservative time filter')
        check(0<=q['flagged']<=q['total']<=q['recent'],'Directional evidence review')
        check(f['available_6h']==f['recent']+f['old']+f['unknown'],'Availability and freshness')
        months=study['monthly']
        check(len({r[0] for r in months})==len(months)==hourly['months'], 'New monthly folds')
        check(sum(m[1] for m in months)==hourly['hours'], 'New test hours')
        loss={k:fsum(m[i+2] for m in months) for i,k in enumerate(keys)}
        for key,row in study['full'].items():
            check(isclose(loss[key]/hourly['hours'],row['mae']), 'New MAE')
            check(isclose(gain(loss['market'],loss[key]),row['gain_pct'],abs_tol=1e-8), 'Paired monthly losses')
            covered=study['covered'][key]
            if covered:
                check(covered['n']==hourly['coverage'][key]['hours'], 'Title hours')
                check(isclose(gain(covered['base_mae'],covered['mae']),covered['gain_pct'],abs_tol=1e-8),'Exposure gains')
        for group,base,key in [('content','both_counts','both'),('increment','prior','expanded'),('zero','market','zero')]:
            check(isclose(gain(loss[base],loss[key]),study[group]['gain_pct'],abs_tol=1e-8),group)
        print(asset, 'source comparison on paired hours',hourly['hours'])
    sessions = data["crude"]["sessions"]
    check(all(a["end"] <= b["start"] for a, b in zip(sessions, sessions[1:])), "Overlapping periods")
    check(sum(s["titles"] for s in sessions) <= data["crude"]["retained_titles"], "Used titles")
    for session in sessions:
        if "review" in session:
            for stage in session["review"].values():
                check(stage["n"] == sum(stage[k] for k in ("supported","unsupported","uncertain")), "Trigger counts")
        for asset in ("Brent", "WTI"):
            row = session[asset]
            if "review" in session:
                check_days(session,asset)
            verify_mae(row, "v2_mae", "v2_gain_pct")
            verify_mae(row, "gated_mae", "gated_gain_pct")
            check(0 <= row["active_hours"] <= session["news_hours"] <= session["hours"], "Exposure")
            if not row["active_hours"]:
                check(isclose(row["gated_mae"], row["baseline_mae"]), "Inactive gate")
    print("Paired hours per crude:", sum(s["hours"] for s in sessions))
    print("Titles in test windows:", sum(s["titles"] for s in sessions))
    equities = data["equities"]
    universe = equities["crude_vs_base"]
    check(sum(v["n"] for v in universe.values()) == equities["asset_hours"], "Equity sample size")
    for row in universe.values():
        verify_mae(row)
    for k in ("same_times_US_CA", "MPC_margin_only_vs_base", "MPC_both_vs_base"):
        verify_mae(equities[k])
    for key in ("PAA_crude_vs_base", "MPC_margin_vs_crude"):
        print(key, "nonpositive after omitting one month:", verify_months(equities[key]))
    for row in data["daily"]["targets"].values():
        verify_mae(row)
    archive = data["DHT"]
    dist = archive["distribution"]
    check(sum(dist["channels"].values()) == dist["matches"] == sum(dist["sessions"].values()), "Time evidence")
    check(dist["added_to_training"] == 0 and not archive["included_in_replay"], "Archive isolation")
    check(sum(archive["counts"].values()) == archive["articles"], "Issuer release categories")
    print("Aggregate checks passed for", data["edition"])


if __name__ == "__main__":
    verify(json.loads(Path(__file__).with_name("metrics.json").read_text(encoding="utf-8")))
