"""Hand-computable synthetic portfolio acceptance. No real prices or labels."""
from dataclasses import replace
from decimal import Decimal as D
import unittest
from .ledger import Account, EPS, SIGNED, freeze_orders

SYMS=tuple("ABCDEFGH")
CLOSE="2026-04-02T16:00:00-04:00"  # Thursday; Good Friday is a market holiday.
O="2026-04-06T09:30:00-04:00"; C="2026-04-06T16:00:00-04:00"


def px(value=100,**by):
    return {s:by.get(s,value) for s in SYMS}


def labels(deflt="Hold",**by):
    return {s:by.get(s,deflt) for s in SYMS}


def acc(**kwargs):
    return Account("W1","software-A","off",SYMS,**kwargs).warmup(CLOSE,px())


def day(a,iso,opens=None,closes=None,events=(),orders=None,**kw):
    return a.advance(iso+'T09:30:00-04:00',iso+'T16:00:00-04:00',opens or px(),closes or px(),events,orders,**kw)


def event(ex,pay,amount="1",ticker="A"):
    return {"ticker":ticker,"kind":"dividend","ex_date":ex,"pay_date":pay,"amount":amount}


class LedgerChecks(unittest.TestCase):
    def test_equal_input_separate_books_at_first_cutoff(self):
        a=acc();b=Account("W2","software-B","on",SYMS).warmup(CLOSE,px())
        self.assertEqual(a.card(),b.card());self.assertEqual(a.card_hash(),b.card_hash())
        order=freeze_orders(a,labels(A="Sell"),O)
        with self.assertRaises(ValueError):b.advance(O,C,px(),px(),orders=order)
        self.assertEqual(b.equity(),100000)
        self.assertEqual(set(a.card()["positions"][0]),{"ticker","shares","avg_entry","raw_close","price_date"})
        self.assertFalse(any(x in str(a.card()) for x in ["2026-04-06","software-A","next_open","adjclose"]))

    def test_five_ratings_to_signed_fixed_fractional_targets(self):
        a=acc(fee_bps=0)
        rated=labels(A="Sell",B="Underweight",C="Hold",D="Overweight",E="Buy")
        order=freeze_orders(a,rated,O)
        self.assertEqual(list(order.targets[:5]),list(map(D,["-125","-62.5","0","62.5","125"])))
        a.advance(O,C,px(),px(),orders=order)
        self.assertEqual(a.cash,100000);self.assertEqual(a.collateral(),18750)
        self.assertEqual(a.daily[0]['gross_exposure'],.375)

    def test_locked_preopen_quantity_gap_down_does_not_increase_shares(self):
        a=acc(fee_bps=0);order=freeze_orders(a,labels(A="Buy"),O)
        a.advance(O,C,px(A=50),px(A=50),orders=order)
        self.assertEqual(a.shares['A'],125);self.assertEqual(a.cash,93750)

    def test_gap_scaled_new_orders_same_fraction_including_cost(self):
        a=acc(fee_bps=10);o=freeze_orders(a,labels("Buy"),O)
        a.advance(O,C,px(200),px(200),orders=o)
        self.assertAlmostEqual(float(a.shares['A']),125/(2*1.001),9)
        self.assertAlmostEqual(float(a.cash),0.,9)
        self.assertLessEqual(abs(a.daily[-1]['gross_exposure']-1.),1e-10)
        self.assertTrue(all(x['increase_scale']==a.fills[0]['increase_scale'] for x in a.fills))
        self.assertEqual(len([x for x in a.order_rows if x['status']=='canceled_unfunded']),8)

    def test_all_short_cash_segregated_and_no_leveraged_purchase(self):
        a=acc(fee_bps=0,borrow_rate=0);a.advance(O,C,px(),px(),orders=freeze_orders(a,labels('Sell'),O))
        self.assertEqual(a.cash,200000);self.assertEqual(a.collateral(),100000);self.assertEqual(a.free_cash(),100000)
        self.assertEqual(a.daily[-1]['gross_exposure'],1.)
        self.assertEqual(a.daily[-1]['net_exposure'],-1.)

    def test_gap_against_short_over_existing_gross_cannot_add(self):
        a=acc(fee_bps=0,borrow_rate=0);a.advance(O,C,px(),px(),orders=freeze_orders(a,labels('Sell'),O))
        nxt='2026-04-07';plan=freeze_orders(a,labels('Sell'),nxt+'T09:30:00-04:00')
        day(a,nxt,px(150),px(150),orders=plan)
        self.assertEqual(a.equity(),50000);self.assertEqual(a.daily[-1]['excess_gross_from_market_drift'],100000.)
        self.assertEqual(len(a.fills),8)

    def test_reverse_covers_before_increase_and_pnl_reconciles(self):
        a=acc(fee_bps=0,borrow_rate=0);a.advance(O,C,px(),px(A=120),orders=freeze_orders(a,labels(A='Sell'),O))
        self.assertEqual(a.equity(),97500)
        o=freeze_orders(a,labels(A='Buy',B='Sell'),'2026-04-07T09:30:00-04:00')
        day(a,'2026-04-07',px(A=120),px(A=120),orders=o)
        self.assertEqual(a.realized['A'],-2500);self.assertEqual(a.basis['A'],120)
        self.assertEqual([x['stage'] for x in a.fills[-3:]],['reduce','increase','increase'])
        self.assertLess(abs(a.equity()-D(97500)),EPS)

    def test_act365_weekend_previous_close_and_cover_open(self):
        a=Account("W1","p","on",SYMS,fee_bps=0,borrow_rate=".03").warmup("2026-04-09T16:00:00-04:00",px())
        f='2026-04-10';mo='2026-04-13'
        day(a,f,px(),px(A=110),orders=freeze_orders(a,labels(A='Sell'),f+'T09:30:00-04:00'))
        day(a,mo,px(A=109),px(),orders=freeze_orders(a,labels(),mo+'T09:30:00-04:00'))
        self.assertEqual(a.borrowed['A'],D(125)*110*D('.03')*3/365)
        self.assertEqual(a.realized['A'],-1125)

    def test_long_short_ex_date_before_open_and_weekend_pay_cash(self):
        for rating,sign in [('Buy',1),('Sell',-1)]:
            a=acc(fee_bps=0,borrow_rate=0)
            a.advance(O,C,px(),px(),orders=freeze_orders(a,labels(A=rating),O))
            before=a.cash
            ex='2026-04-07'
            day(a,ex,px(A=99),px(A=99),[event(ex,'2026-04-11')],orders=freeze_orders(a,labels(),ex+'T09:30:00-04:00'))
            self.assertEqual(a.divs['A'],125*sign);self.assertEqual(a.equity(),100000)
            self.assertEqual(a.shares['A'],0);self.assertEqual(a.card()['dividend_receivable' if sign>0 else 'dividend_payable'],125)
            cash=a.cash;day(a,'2026-04-13')
            self.assertEqual(a.cash-cash,125*sign);self.assertEqual(a.unsettled,{})
            self.assertEqual(a.action_rows[-1]['date'],'2026-04-11')
            self.assertEqual(a.action_rows[-1]['posted_before_open'],'2026-04-13')

    def test_buying_on_ex_date_does_not_earn_dividend(self):
        a=acc(fee_bps=0);a.advance(O,C,px(),px(),[event('2026-04-06','2026-04-07')],freeze_orders(a,labels(A='Buy'),O))
        self.assertEqual(a.divs['A'],0)

    def test_split_applies_to_positions_and_pre_split_locked_quantity(self):
        a=acc(fee_bps=0,borrow_rate=0);a.advance(O,C,px(),px(),orders=freeze_orders(a,labels(A='Buy'),O))
        ev=dict(ticker='A',kind='split',ex_date='2026-04-07',ratio='2')
        book=freeze_orders(a,labels(A='Overweight'),'2026-04-07T09:30:00-04:00')
        day(a,'2026-04-07',px(A=50),px(A=50),[ev],book)
        self.assertEqual(a.shares['A'],125);self.assertEqual(a.basis['A'],50);self.assertEqual(a.equity(),100000)

    def test_holiday_future_tape_does_not_change_card_orders_or_same_open_fills(self):
        a,b=acc(),acc();o=freeze_orders(a,labels(A='Buy'),O);p=freeze_orders(b,labels(A='Buy'),O)
        self.assertEqual(o,p);self.assertEqual(a.at.weekday(),3)
        a.advance(O,C,px(A=101),px(A=500),orders=o)
        b.advance(O,C,px(A=101),px(A=20),orders=p)
        self.assertEqual(a.fills,b.fills);self.assertNotEqual(a.card_hash(),b.card_hash())
        self.assertEqual(a.daily[0]['days_since_mark'],4)
        earlier=list(a.fills);locked=o.order_sha256
        day(a,'2026-04-07',px(A=999),px(A=1))
        self.assertEqual(earlier,a.fills);self.assertEqual(locked,p.order_sha256)

    def test_reject_backdate_wrong_open_invalid_action_and_forged_order_atomically(self):
        a=acc();o=freeze_orders(a,labels(A='Buy'),O);h=a.card_hash()
        for op,book,acts in [('2026-04-07T09:30:00-04:00',o,[]),
                             (O,replace(o,targets=(D(99),)*8),[]),(O,o,[event('2026-04-07','2026-04-01')])]:
            with self.assertRaises(ValueError):a.advance(op,op[:10]+'T16:00:00-04:00',px(),px(),acts,book)
            self.assertEqual((a.card_hash(),a.fills),(h,[]))
        with self.assertRaises(ValueError):freeze_orders(a,labels(),CLOSE)

    def test_missing_quote_and_missing_borrow_stay_pending(self):
        a=acc(fee_bps=0)
        a.advance(O,C,px(A=None),px(A=None),orders=freeze_orders(a,labels(A='Buy',B='Sell'),O),unborrowable=['B'])
        self.assertEqual(set(a.pending),{'A','B'});self.assertEqual(a.mark_dates['A'],'2026-04-02')
        day(a,'2026-04-07',px(A=50),px(A=50))
        self.assertEqual(a.shares['A'],125);self.assertEqual(a.shares['B'],-125);self.assertFalse(a.pending)

    def test_new_window_cannot_inherit_cash_or_entitlements(self):
        a=acc(fee_bps=0);a.advance(O,C,px(),px(),orders=freeze_orders(a,labels(A='Buy'),O))
        day(a,'2026-04-07',events=[event('2026-04-07','2026-05-20')])
        b=Account('W2','p','on',SYMS).warmup('2026-05-06T16:00:00-04:00',px())
        self.assertEqual(b.equity(),100000);self.assertEqual(b.unsettled,{});self.assertTrue(a.unsettled)

if __name__=='__main__':unittest.main()
