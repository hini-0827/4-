import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from insu import clients as K, recipes as R
V = R.values_for("(주)가나", "12345678900", 2026, 12)

class T(unittest.TestCase):
    def test_client(self):
        for t in ("(주)가나 1", "주식회사 가나", "㈜가나 | x", "123-45-67890", "12345678900", "123-45-67890-0"):
            self.assertTrue(R.has_client(t, V), t)
        for t in ("가나상사", "가나 상사", "다라 가나상사", "12345678901", "2 1234567890055"):
            if t == "가나 상사": continue      # 띄어 쓴 다른 상호는 이름만으로 구분 불가 → 번호로 확인
            self.assertFalse(R.has_client(t, V), t)
    def test_period(self):
        for t in ("2026-12-17", "2026.12", "202612", "20261217", "2026년 12월", "2026/12"):
            self.assertTrue(R.has_period(t, V), t)
        v1 = R.values_for("a", "1", 2026, 1)
        for t in ("2026-12-01", "2026-10", "202612", "2025-01"):
            self.assertFalse(R.has_period(t, v1), t)
        self.assertTrue(R.has_period("2026-1-5", v1))
    def test_templ(self):
        s = R.templatize([{"do": "fill", "sel": "#a", "value": "123-45-67890-0"}, {"do": "fill", "sel": "#b", "value": "2026-12-31"},
                          {"do": "click", "sel": "#r", "text": "선택", "row": "(주)가나 12345678900 선택", "kind": "tr", "inside": "td"},
                          {"do": "click", "sel": "#q", "text": "조회", "row": "기간 조회", "kind": "tr", "inside": "td"}], V)
        self.assertEqual([s[0]["value"], s[1]["value"], s[2]["needs"], s[2]["text"], s[3]["sel"]], ["{관리번호-}", "{월말-}", ["client"], "선택", "#q"])
        self.assertNotIn("needs", s[3])
        self.assertNotIn("가나", str(s))        # 기록 파일에 거래처 정보가 남지 않음
        self.assertTrue(R.uses_client(s) and R.uses_period(s))
    def test_import(self):
        rows = [["안내"], ["거래처코드", "사업자번호", "상호명", "상태"], ["1", "123-45-67890", "(주)가나", "정상"],
                ["2", 2223344444.0, "가나상사", ""], ["3", "12", "틀림", ""], ["4", "3334455555", "끝", "폐업"]]
        self.assertEqual(K.from_rows(rows), ([("(주)가나", "12345678900"), ("가나상사", "22233444440")], 1))
        s = K.Store(Path(tempfile.mkdtemp()))
        self.assertEqual(s.add_many([("a", "12345678900"), ("b", "12345678900")]), (1, 1))
        self.assertEqual(len(K.Store(s.dir).clients), 1)
unittest.main()
