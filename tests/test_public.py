"""公開データの境界テスト。通信なし。 python3 -m unittest discover tests"""
import json, pathlib, re, subprocess, sys, unittest
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
PAGES = ("docs/index.html", "docs/v2/index.html")


def src():
    row = {k: 0 for k in ("days", "nights", "bookings", "occupancy", "adr", "gross", "fee", "net", "rent", "internet",
                          "linen", "cleaning", "utility", "misc", "other_cost", "cost", "profit")}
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


class Split(unittest.TestCase):
    """光熱費と消耗品ほかを分けて出す。足すと元の合計（利益の計算に使う other_cost）に戻ること"""
    def test_published_data_adds_up(self):
        for f in ("data.json", "live.json"):
            for m in json.loads((ROOT / "docs" / f).read_text())["months"]:
                self.assertEqual((m.get("utility") or 0) + (m.get("misc") or 0), m["other_cost"], f + m["month"])

    def test_pages_show_both(self):
        for page in PAGES:
            s = (ROOT / page).read_text()
            self.assertNotIn("光熱・消耗品ほか", s)
            self.assertNotIn("請求がまだ", s)  # 請求の有無は台帳から分からない（2026-12-30 監査）
            self.assertNotRegex(s, "まだ届いていない|未着")  # 10月分の電気は 12/15 に受領ずみだった
            self.assertIn("7月の電気・ガスは、開業前の分として初期投資に入っています", s)
            for w in ('["光熱費","utility"', '["消耗品ほか","misc"', '["光熱費",-', '["消耗品ほか",-', 'utility:s("utility")', 'misc:s("misc")'):
                self.assertIn(w, s, page)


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


class CashNote(unittest.TestCase):
    """個人口座から移した分を台帳につけたら、口座の残高が通帳そのものではないと書く（2026-12-30）"""
    def note(self, page, cash):
        js = re.search(r"^const cashBase=.*?^  return .*?\n", (ROOT / page).read_text(), re.S | re.M).group(0)
        code = 'const yen=v=>"¥"+v.toLocaleString();' + js + f'\nconsole.log(mixNote({json.dumps({"generated": "2026-12-30 09:00", "cash": cash})}))'
        return subprocess.run(["node", "-e", code], capture_output=True, text=True, check=True).stdout

    def test_moved(self):
        for page in PAGES:
            a = self.note(page, {"bank_date": "2026/11/30", "moved": 336310, "moved_dates": ["2026/12/30"]})
            self.assertIn("11/30 の通帳の額に、そのあと（12/30）の入金と出金の差し引き ¥336,310 を足した額です。預かり中は 12/30 時点", a)
            b = self.note(page, {"bank_date": "2026/11/30"})
            self.assertIn("口座は 11/30 時点、預かり中は 12/30 時点", b); self.assertNotIn("足した額", b)

    def test_bank_source(self):
        for page in PAGES:
            js = re.search(r"^const checkedOn=.*?\nconst bankNote=.*?\n", (ROOT / page).read_text(), re.S | re.M).group(0)
            run = lambda c: subprocess.run(["node", "-e", js + f"\nconsole.log(bankNote({json.dumps(c)}))"], capture_output=True, text=True, check=True).stdout
            self.assertIn("自動で取り込んだ 2027/01/04 時点の額です（通帳と合わせたのは 2026/12/30 まで）", run({"bank_src": "mf", "bank_date": "2027/01/04", "bank_checked": "2026/12/30"}))
            self.assertIn("2026/12/30 の取引まで記帳した通帳の金額", run({"bank_date": "2026/12/30"}))


class Dividend(unittest.TestCase):
    """配当（2026-12-30）：名前はカタカナだけ・両ページで同じ計算の並べ方・足し引きが画面の上で合う"""
    V = {"keep": 300000, "n": 4, "as_of": "2026/12/30", "bank": 397644, "held": 0, "open": 122495, "unbooked": 17993, "owed": 1000, "already": 0, "ref": ["2026-09"], "paid": [{"date": "2027/01/31", "name": "樹下", "amount": 5}],
         "now": {"month": "2026-12", "each": 0, "left": 1, "total": 0},
         "next": {"month": "2027-01", "income": 248430, "rent": 70000, "internet": 11440, "linen": 19107, "utility": 17586, "misc": 26011, "before": 0, "left": 360442, "each": 15110, "total": 60440}}

    def test_names_are_masked(self):
        import make_public
        out = make_public.public(dict(src(), dividend=self.V))["dividend"]
        self.assertEqual(out["paid"], [{"date": "2027/01/31", "name": "キノシタ", "amount": 5}])
        self.assertIsNone(make_public.public(src())["dividend"])  # 計算が無い版でも止まらない

    def test_same_block_on_both_pages_and_rows_add_up(self):
        got = [re.search(r"^// 配当（額の計算.*?^];\n", (ROOT / p).read_text(), re.S | re.M).group(0) for p in PAGES]
        self.assertEqual(*got)
        js = 'const yen=n=>(n<0?"−":"")+"¥"+Math.round(Math.abs(n)).toLocaleString("ja-JP"),mo=k=>`${+k.slice(5)}月`;' + got[0]
        rows = json.loads(subprocess.run(["node", "-e", js + f"\nconsole.log(JSON.stringify(divCalc({json.dumps(self.V)})))"], capture_output=True, text=True, check=True).stdout)
        num = lambda t: int(t.replace("−", "-").replace("¥", "").replace(",", ""))
        k = next(i for i, r in enumerate(rows) if len(r) > 2 and r[2] == "key")
        self.assertEqual(sum(num(r[1]) for r in rows[:k]), num(rows[k][1]))
        self.assertEqual(num(rows[k][1]) + num(rows[k + 1][1]), num(rows[k + 2][1]))
        self.assertEqual(num(rows[k + 2][1]) // 4, num(rows[k + 3][1]))


    def test_range_of_dividend_and_yield_low_to_high(self):
        """配当と利回りを「低い場合〜高い場合」の幅で見せる（2026-12-30 樹下さん）。内訳の表は 手取り→残るお金→配当"""
        block = re.search(r"^// 配当（額の計算.*?^];\n", (ROOT / PAGES[0]).read_text(), re.S | re.M).group(0)
        js = 'const yen=n=>(n<0?"−":"")+"¥"+Math.round(Math.abs(n)).toLocaleString("ja-JP"),mo=k=>`${+k.slice(5)}月`;' + block
        V = dict(self.V, ref=["2026-09", "2026-10", "2026-11"], avg_net=256804,
                 **{"yield": {"months": 2, "equity_each": 750000, "booked": {"sum": 8004, "year": 48024, "rate": 6.4}, "avg": {"sum": 58996, "year": 353976, "rate": 47.0}}},
                 plan=[{"month": "2027-01", "net": 122525, "net_avg": 256804, "left": 332019, "each": 8004, "left_avg": 454846, "each_avg": 38711},
                       {"month": "2027-02", "net": 50700, "net_avg": 256804, "left": 192616, "each": 0, "left_avg": 381142, "each_avg": 20285}])
        run = lambda call: subprocess.run(["node", "-e", js + f"\nconst V={json.dumps(V)};console.log(JSON.stringify({call}))"], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(run("divTop(V)")), [
            ["年の利回り（想定）", "6.4% 〜 47.0%", "1人の出資 ¥750,000 に対して"],  # 小数1桁（47 でなく 47.0）
            ["1月末の配当（1人）", "¥8,004 〜 ¥38,711", "4人で ¥32,016 〜 ¥154,844"],
            ["1月〜2月の2か月の配当（1人）", "¥8,004 〜 ¥58,996", "4人で ¥32,016 〜 ¥235,984"]])  # 年に直した額は出さない（12か月を積み上げる・2026-12-30 監査）
        self.assertNotIn("1年に直すと", json.loads(run("divCases(V)")))
        bars = json.loads(run("divRange(V)"))
        self.assertEqual(re.findall(r'rg-v">(.*?) 〜 <b>(.*?)</b>.*?left:([\d.]+)%;width:([\d.]+)%', bars), [("¥8,004", "¥38,711", "20.7", "79.3"), ("¥0", "¥20,285", "0.0", "52.4")])
        cases = json.loads(run("divCases(V)"))
        self.assertEqual(re.findall(r'cs-k">(.*?)<.*?cs-r num">(.*?)<.*?cs-s">(.*?)<', cases), [("低い場合", "年 6.4%", "2か月で1人 ¥8,004"), ("高い場合", "年 47.0%", "2か月で1人 ¥58,996")])
        html = json.loads(run("divPlan(V,'')"))
        rows = re.findall(r"<tr><td>2027年1月</td><td>(.*?)</td><td>(.*?)</td><td><b>(.*?)</b></td></tr>", html)
        self.assertEqual(rows, [("¥122,525", "¥332,019", "¥8,004"), ("¥256,804", "¥454,846", "¥38,711")])
        self.assertIn("高い場合（毎月の手取りが9〜11月の平均 ¥256,804 以上）", html)
        # 四半期に1回の振り込み（2026-12-30 樹下さん）：上の数字と棒は振り込む月だけ・内訳は配らない月を「—」に・計算は次に振り込む月
        Q = dict(V, pl={"profit": 1}, pay_months=[3, 6, 9, 12], pay_next=dict(self.V["next"], month="2027-03"),
                 plan=[dict(V["plan"][0], pay=False, each=0, each_avg=0), dict(V["plan"][1], pay=False, each_avg=0), {"month": "2027-03", "pay": True, "net": 278765, "net_avg": 278765, "left": 371216, "each": 17804, "left_avg": 682570, "each_avg": 95642}])
        runq = lambda call: json.loads(subprocess.run(["node", "-e", js + f"\nconst V={json.dumps(Q)};console.log(JSON.stringify({call}))"], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(runq("divTop(V)")[1], ["3月末の配当（1人）", "¥17,804 〜 ¥95,642", "4人で ¥71,216 〜 ¥382,568"])
        self.assertEqual(runq("divTop(V)")[2][0], "1月〜3月の2か月の配当（1人）".replace("2か月", f"{Q['yield']['months']}か月"))
        self.assertEqual(re.findall(r'rg-m">(.*?)<', runq("divRange(V)")), ["3月末"])
        self.assertEqual(re.findall(r"<td>2027年(\d+)月</td><td>.*?</td><td>.*?</td><td><b>(.*?)</b>", runq("divPlan(V,'')"))[:3], [("1", "—"), ("2", "—"), ("3", "¥17,804")])
        self.assertIn("3月末までに届くAirbnbの入金", json.dumps(runq("divCalc(V)"), ensure_ascii=False))
        self.assertIn("3・6・9・12月の月末に", runq("divNotes(V,'x')")[0]); self.assertIn("振り込みは3か月に1回です", runq("divNotes(V,'x')")[0])
        rules = runq("divRules(V)")  # ルールは短い3行＋計算の例（2026-12-30 樹下さん「長い文章でなくシンプルに」）
        self.assertEqual(re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", rules), [("いつ", "3・6・9・12月の月末"), ("条件", "立替を返したあとの残りが30万円以上"), ("配る額", "30万円を超えた分を4人で等分")])
        self.assertEqual(re.findall(r"<small>(.*?)</small>([^<]*)", rules), [("月末の残り", "¥360,442"), ("口座に残す", "¥300,000"), ("分ける額", "¥60,442"), ("1人の配当", "¥15,110")])
        for page in PAGES:  # お金は配当が先・立替へ切り替え（2026-12-30 樹下さん）
            html = (ROOT / page).read_text()
            if "v2" in page:
                self.assertEqual(html.count('<a href="#dividend" aria-current="page">配当</a><a href="#cash">立替</a>') + html.count('<a href="#dividend">配当</a><a href="#cash" aria-current="page">立替</a>'), 2)
                self.assertIn('<a href="#dividend" data-tab="cash">', html)  # 下のメニューの「お金」は配当を開く
            else:
                self.assertLess(html.index('href="#dividend"'), html.index('href="#tatekae"'), page)


if __name__ == "__main__":
    unittest.main()
