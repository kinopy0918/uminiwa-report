"""公開データの境界テスト。通信なし。 python3 -m unittest discover tests"""
import json, pathlib, re, subprocess, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PAGES = ("docs/index.html", "docs/v2/index.html")


def src():
    row = {k: 0 for k in ("days", "nights", "bookings", "occupancy", "adr", "gross", "fee", "net", "rent", "internet",
                          "linen", "cleaning", "other_cost", "cost", "profit")}
    return {"generated": "g", "opening": "o", "ledger_until": "l", "initial": {}, "bands": [], "views": {}, "rank": {},
            "months": [dict(row, month="2026-12", status="実績", market={"diff": 1}, secret="x")], "detail": {"2026-12": {"stays": 6}},
            "experiments": [], "on_books": {"stays": 1}, "cash": {"bank": 1}, "guests": {}, "heatmap": {},
            "unconfirmed": [{"who": "取引先太郎", "amount": 5}],
            "tatekae": {"people": [{"name": "樹下", "open": 1}], "equity_people": [], "monthly": {}, "kana": {"樹下": "キノシタ"},
                        "line": [{"store": "秘密商店", "payer": "知らない人", "what": "洗剤", "amount": 9}]}}


class Public(unittest.TestCase):
    def test_masks_names_and_keeps_money(self):
        import make_public
        out = make_public.public(src())
        s = json.dumps(out, ensure_ascii=False)
        for ng in ("樹下", "秘密商店", "知らない人", "取引先太郎", "secret"):
            self.assertNotIn(ng, s)
        self.assertEqual(out["unconfirmed_total"], 5)
        self.assertEqual(out["months"][0]["stays"], 6)
        self.assertEqual(out["on_books"], {"stays": 1})


class Receipt(unittest.TestCase):
    def test_new_receipt_text_is_hidden_until_audited(self):
        import make_public
        self.assertNotIn("洗剤", json.dumps(make_public.public(src(), shown=set()), ensure_ascii=False))
        self.assertIn("洗剤", json.dumps(make_public.public(src(), shown={"洗剤"}), ensure_ascii=False))


class Audited(unittest.TestCase):
    """監査ずみの版(data.json)を作るとき：指定した月より後は「実績」にしない・新しい領収書の文は許した分だけ出す"""
    def test_until_and_mask(self):
        import make_public
        d = src(); d["months"].insert(0, dict(d["months"][0], month="2026-11"))
        d["tatekae"]["line"].append({"payer": "樹下", "what": "秘密の協会", "amount": 1})
        base = {"tatekae": {"line": [{"what": "洗剤"}]}}
        out = make_public.audited(d, base, "2026-11", [])
        self.assertEqual([(m["month"], m["status"]) for m in out["months"]], [("2026-11", "実績"), ("2026-12", "今月")])
        s = json.dumps(out, ensure_ascii=False)
        self.assertIn("洗剤", s); self.assertNotIn("秘密の協会", s)
        self.assertIn("秘密の協会", json.dumps(make_public.audited(d, base, "2026-11", ["秘密の協会"]), ensure_ascii=False))


class Merge(unittest.TestCase):
    """利回りなどの元になる「実績」は監査を通した月だけ。新しい月は最新の数字を「速報」で出す"""
    def run_js(self, page, live):
        js = re.search(r"^const mergeLive=.*?(?=^const getJSON)", (ROOT / page).read_text(), re.S | re.M).group(0)
        base = {"generated": "old", "cash": 1, "bands": "監査", "initial": "監査", "months": [{"month": "2026-11", "status": "実績", "profit": 1}, {"month": "2026-12", "status": "予約済み", "profit": 2}]}
        code = js + f"\nconsole.log(JSON.stringify(mergeLive({json.dumps(base)},{json.dumps(live)})))"
        return json.loads(subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout)

    def test_live(self):
        live = {"generated": "new", "cash": 9, "bands": "新", "initial": "新", "tatekae": {}, "months": [
            {"month": "2026-11", "status": "実績", "profit": 999}, {"month": "2026-12", "status": "実績", "profit": 7}, {"month": "2027-01", "status": "今月", "profit": 3}]}
        for page in PAGES:
            r = self.run_js(page, live)
            self.assertEqual([(m["status"], m["profit"]) for m in r["months"]], [("実績", 1), ("速報", 7), ("今月", 3)], page)
            self.assertEqual((r["cash"], r["bands"], r["initial"], r["generated"]), (9, "監査", "監査", "new"), page)

    def test_without_live_falls_back(self):
        for page in PAGES:
            self.assertEqual(self.run_js(page, None)["cash"], 1, page)


if __name__ == "__main__":
    unittest.main()
