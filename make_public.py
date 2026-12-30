"""非公開の data.json から、公開ページに出してよい数字だけを抜いて docs/data.json を作る。
出さないもの: 個人名・取引先名・口座の個別の動き・注文番号（unconfirmed は件数と金額だけ）。
使い方: python3 make_public.py <非公開data.json> <docs/data.json> <監査を通した最後の月 2026-11> [出してよい領収書の内容文 …]"""
import json, sys
keep = ("month", "status", "days", "nights", "bookings", "occupancy", "adr", "gross", "fee", "net",
        "rent", "internet", "linen", "cleaning", "utility", "misc", "other_cost", "cost", "profit")
def mask_tatekae(t):
    """公開ページでは立替者をカタカナの苗字にする（2026-11-15 本人「カタカナで身内だけ」）。店名は出さない"""
    kana = t.get("kana", {})
    k = lambda n: kana.get(n, "その他")
    t = dict(t)
    t["people"] = [dict(p, name=k(p["name"])) for p in t["people"]]
    t["equity_people"] = [dict(e, name=k(e["name"])) for e in t.get("equity_people", [])]
    t["monthly"] = {m: {k(n): v for n, v in x.items()} for m, x in t.get("monthly", {}).items()}
    t["line"] = None if t.get("line") is None else [{**{a: v for a, v in i.items() if a != "store"}, "payer": k(i["payer"])} for i in t["line"]]
    t.pop("kana", None)
    return t


def mask_dividend(v, kana):
    """配当の見込みと、振り込んだ配当。名前は立替と同じくカタカナの苗字だけ（2026-12-30）"""
    return v and {**v, "paid": [{"date": x["date"], "name": kana.get(x["name"], "その他"), "amount": x["amount"]} for x in v["paid"]]}


def public(d, shown=None):
    """shown＝内容の文章を出してよい領収書（監査済みの版に載っているもの）。None なら全部出す。
    領収書の文章は自動読み取りなので、店名・個人名が混ざる。新しいものは監査まで伏せる（2026-12-30）"""
    months = []
    for m in d["months"]:
        x = d["detail"].get(m["month"], {})
        row = {k: m[k] for k in keep}
        row.update({k: x.get(k) for k in ("stays", "net_per_turnover", "guests", "bands", "views", "view_days", "bookings_made", "cvr", "rank_avg")})
        months.append(row)
    tk = mask_tatekae(d["tatekae"])
    if shown is not None:
        for i in tk["line"] or []:
            if i["what"] not in shown:
                i["what"] = "（内容は確認後に表示）"
    return {
        "generated": d["generated"], "opening": d["opening"], "ledger_until": d["ledger_until"],
        "initial": d["initial"],                     # 科目別の合計のみ（取引先名なし）
        "months": months,
        "on_books": d.get("on_books"),
        "bands": d["bands"],
        "views": d["views"],
        "rank": d["rank"],
        "experiments": [{k: e.get(k) for k in ("id", "title", "status", "started", "planned", "days", "verdict", "detail", "judge_on", "owner")} for e in d["experiments"]],
        "tatekae": tk,
        "dividend": mask_dividend(d.get("dividend"), d["tatekae"].get("kana", {})),
        "cash": d.get("cash"),
        "guests": d.get("guests"),  # 国・人数・年代の集計のみ（名前・予約コードなし）
        "heatmap": d.get("heatmap"),  # 明日から30日の検索順位と相場比（倍率）だけ
        "unconfirmed_total": sum(u["amount"] for u in d.get("unconfirmed", [])),
    }


def audited(d, base, until, extra):
    """監査ずみの版。until（例 2026-11）より後の月は「実績」にしない。領収書の文は、前の版にあるものと extra だけ出す（2026-12-30 監査）"""
    out = public(d, shown={i["what"] for i in base["tatekae"]["line"] or []} | set(extra))
    for m in out["months"]:
        if m["month"] > until and m["status"] == "実績":
            m["status"] = "今月"
    return out


if __name__ == "__main__":
    src, dst, until, *extra = sys.argv[1:]
    out = audited(json.load(open(src)), json.load(open(dst)), until, extra)
    json.dump(out, open(dst, "w"), ensure_ascii=False, indent=1)
