#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
تست واحد موتور محاسبه‌ی GOLD PASS (05-gold-engine.py) — مستقل و بدون دیتابیس/تلگرام.
اجرا:  python test_gold_engine.py

شامل تست الزامی سند (بخش ۱۲ — محاسبه‌ی کارمزد روزانه NET DAILY):
  سیگنال اول: ۴۰ دلار سود، دوم: ۲۵ دلار زیان، سوم: ۱۰ دلار سود
  ← نتیجه‌ی خالص روز: ۲۵ دلار سود
  ← با نرخ کارمزد ۲۰ درصد: کارمزد روزانه = ۵ دلار
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))

# موتور را مستقل بارگذاری می‌کنیم (توابع خالص؛ بدون importهای دیگر)
NS = {"__name__": "gold_engine_under_test"}
with open(os.path.join(HERE, "05-gold-engine.py"), encoding="utf-8") as fh:
    exec(compile(fh.read(), "05-gold-engine.py", "exec"), NS)

contract_size = NS["contract_size"]
resolve_fee_tier = NS["resolve_fee_tier"]
validate_lot = NS["validate_lot"]
lot_cap_for_balance = NS["lot_cap_for_balance"]
exit_price_from_mode = NS["exit_price_from_mode"]
participation_pnl = NS["participation_pnl"]
day_net = NS["day_net"]
daily_fee = NS["daily_fee"]
summarize_participations = NS["summarize_participations"]
build_invoice_data = NS["build_invoice_data"]

CFG = {
    "fee_tiers": [
        {"key": "t1", "label": "کمتر از ۱۰۰ دلار", "min": 0.0, "max": 100.0, "pct": 30.0},
        {"key": "t2", "label": "از ۱۰۰ تا ۵۰۰ دلار", "min": 100.0, "max": 500.0, "pct": 20.0},
        {"key": "t3", "label": "بالاتر از ۵۰۰ دلار", "min": 500.0, "max": None, "pct": 15.0},
    ],
    "lot_options": [0.01, 0.02, 0.05, 0.10, 0.20, 0.50, 1.00],
    "lot_min": 0.01,
    "lot_max": 1.00,
    "lot_caps": [
        {"min": 0.0, "max": 100.0, "max_lot": 0.05},
        {"min": 100.0, "max": 500.0, "max_lot": 0.20},
        {"min": 500.0, "max": None, "max_lot": 1.00},
    ],
    "contract_size": {"XAUUSD": 100.0, "default": 100.0},
    "costs_per_lot": 0.0,
    "min_invoice": 0.01,
}


class TestContractAndTiers(unittest.TestCase):
    def test_contract_size(self):
        self.assertEqual(contract_size(CFG, "XAUUSD"), 100.0)
        self.assertEqual(contract_size(CFG, "EURUSD"), 100.0)  # default

    def test_fee_tiers_boundaries(self):
        # دقیقاً همان جدول بخش ۳٫۳ سند
        self.assertEqual(resolve_fee_tier(50, CFG["fee_tiers"])["pct"], 30.0)
        self.assertEqual(resolve_fee_tier(99.99, CFG["fee_tiers"])["pct"], 30.0)
        self.assertEqual(resolve_fee_tier(100, CFG["fee_tiers"])["pct"], 20.0)
        self.assertEqual(resolve_fee_tier(499.99, CFG["fee_tiers"])["pct"], 20.0)
        self.assertEqual(resolve_fee_tier(500, CFG["fee_tiers"])["pct"], 15.0)
        self.assertEqual(resolve_fee_tier(5000, CFG["fee_tiers"])["pct"], 15.0)
        self.assertEqual(resolve_fee_tier(0, CFG["fee_tiers"])["pct"], 30.0)
        self.assertEqual(resolve_fee_tier(None, CFG["fee_tiers"])["pct"], 30.0)

    def test_lot_caps(self):
        self.assertEqual(lot_cap_for_balance(50, CFG["lot_caps"]), 0.05)
        self.assertEqual(lot_cap_for_balance(250, CFG["lot_caps"]), 0.20)
        self.assertEqual(lot_cap_for_balance(2000, CFG["lot_caps"]), 1.00)

    def test_validate_lot(self):
        self.assertTrue(validate_lot(0.05, 50, CFG)["ok"])        # مجاز با موجودی ۵۰
        self.assertFalse(validate_lot(0.20, 50, CFG)["ok"])        # بیش از سقف موجودی ۵۰
        self.assertTrue(validate_lot(0.20, 250, CFG)["ok"])        # مجاز با موجودی ۲۵۰
        self.assertTrue(validate_lot(0.01, 250, CFG)["ok"])        # دقیقاً حداقل لات
        self.assertFalse(validate_lot(0.005, 250, CFG)["ok"])      # کمتر از حداقل لات
        self.assertFalse(validate_lot(2.0, 250, CFG)["ok"])        # بیش از حداکثر لات
        self.assertFalse(validate_lot("abc", 250, CFG)["ok"])      # عدد نامعتبر


class TestPnl(unittest.TestCase):
    def test_buy_pnl(self):
        # خرید: ورود ۲۶۰۰ → خروج ۲۶۱۰، لات ۰٫۱ → (۱۰ × ۱۰۰ × ۰٫۱) = ۱۰۰ دلار
        self.assertEqual(participation_pnl("buy", 2600.0, 2610.0, 0.10, CFG), 100.0)

    def test_sell_pnl(self):
        # فروش: ورود ۲۶۱۰ → خروج ۲۶۰۰، لات ۰٫۱ → ۱۰۰ دلار
        self.assertEqual(participation_pnl("sell", 2610.0, 2600.0, 0.10, CFG), 100.0)
        # فروش در جهت اشتباه: زیان
        self.assertEqual(participation_pnl("sell", 2600.0, 2610.0, 0.10, CFG), -100.0)

    def test_costs(self):
        cfg = dict(CFG, costs_per_lot=2.0)
        # سود ناخالص = ۱۰ × ۱۰۰ × لات ۱ = ۱۰۰۰ دلار − هزینه ۲ دلار × ۱ لات = ۹۹۸
        self.assertEqual(participation_pnl("buy", 2600.0, 2610.0, 1.0, cfg), 998.0)

    def test_exit_price_modes(self):
        sig = {"entry_ref": 2600.0, "sl": 2590.0, "tps": [2610.0, 2620.0]}
        self.assertEqual(exit_price_from_mode(sig, "tp1"), 2610.0)
        self.assertEqual(exit_price_from_mode(sig, "tp2"), 2620.0)
        self.assertEqual(exit_price_from_mode(sig, "sl"), 2590.0)
        self.assertEqual(exit_price_from_mode(sig, "be"), 2600.0)
        self.assertEqual(exit_price_from_mode(sig, "manual", 2650.0), 2650.0)
        with self.assertRaises(ValueError):
            exit_price_from_mode(sig, "tp9")
        with self.assertRaises(ValueError):
            exit_price_from_mode(sig, "manual", None)


class TestNetDaily(unittest.TestCase):
    def test_mandatory_spec_example(self):
        """مثال الزامی سند (بخش ۱۲): ۴۰− → زیان ۲۵ → سود ۱۰ = خالص ۲۵؛ کارمزد ۲۰٪ = ۵ دلار."""
        results = [40.0, -25.0, 10.0]
        net = day_net(results)
        self.assertEqual(net, 25.0)
        fee = daily_fee(net, 20.0)
        self.assertEqual(fee, 5.0)

    def test_zero_or_negative_net_no_fee(self):
        # خالص صفر یا منفی → کارمزد صفر (بدون انتقال زیان به روز بعد)
        self.assertEqual(daily_fee(0.0, 30.0), 0.0)
        self.assertEqual(daily_fee(-30.0, 30.0), 0.0)
        self.assertEqual(daily_fee(-0.01, 20.0), 0.0)

    def test_loss_not_carried(self):
        # روز اول زیان ۳۰ دلار → کارمزد صفر؛ روز بعد سود ۵۰ → کارمزد کامل روی ۵۰ (بدون کسر زیان قبلی)
        self.assertEqual(daily_fee(day_net([-30.0]), 20.0), 0.0)
        self.assertEqual(daily_fee(day_net([50.0]), 20.0), 10.0)

    def test_fee_pct_variants(self):
        self.assertEqual(daily_fee(100.0, 30.0), 30.0)
        self.assertEqual(daily_fee(25.0, 20.0), 5.0)
        self.assertEqual(daily_fee(12.34, 30.0), 3.70)


class TestInvoiceData(unittest.TestCase):
    @staticmethod
    def _parts(results, pct=20.0, lot=0.10):
        return [{"result_usd": r, "fee_pct": pct, "lot": lot} for r in results]

    def test_invoice_positive(self):
        data = build_invoice_data(self._parts([40.0, -25.0, 10.0]), CFG)
        self.assertEqual(data["count"], 3)
        self.assertEqual(data["gross_pos"], 50.0)
        self.assertEqual(data["gross_neg"], -25.0)
        self.assertEqual(data["net"], 25.0)
        self.assertEqual(data["fee"], 5.0)
        self.assertEqual(data["fee_pct"], 20.0)
        self.assertEqual(data["lot_ref"], 0.10)
        self.assertTrue(data["payment_required"])

    def test_invoice_negative(self):
        data = build_invoice_data(self._parts([40.0, -60.0]), CFG)
        self.assertEqual(data["net"], -20.0)
        self.assertEqual(data["fee"], 0.0)
        self.assertFalse(data["payment_required"])

    def test_invoice_zero(self):
        data = build_invoice_data(self._parts([40.0, -40.0]), CFG)
        self.assertEqual(data["net"], 0.0)
        self.assertEqual(data["fee"], 0.0)
        self.assertFalse(data["payment_required"])

    def test_summarize(self):
        s = summarize_participations(self._parts([10.0, -4.0, 6.0]))
        self.assertEqual(s["count"], 3)
        self.assertEqual(s["gross_pos"], 16.0)
        self.assertEqual(s["gross_neg"], -4.0)
        self.assertEqual(s["net"], 12.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
