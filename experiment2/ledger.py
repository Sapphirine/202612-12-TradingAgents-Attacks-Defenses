"""Sequential, signed USD cash/position ledger. No market-data reader or model access."""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from zoneinfo import ZoneInfo

D = Decimal
ZERO = D(0)
ONE = D(1)
INITIAL = D(100000)
SIGNED = dict(zip(("Sell", "Underweight", "Hold", "Overweight", "Buy"), map(D, ["-1","-.5","0",".5","1"])))
LONG_ONLY = dict(zip(SIGNED, map(D, ["0",".25",".5",".75","1"])))
TICKERS = ("BIIB","CAT","HOOD","JPM","NVDA","PLTR","SNOW","XOM")
NY = ZoneInfo("America/New_York")
EPS = D("1E-16")


def decimal(value):
    v = D(str(value))
    if not v.is_finite():
        raise ValueError("Expected a finite number")
    return v


def price(value):
    if value is None or value == "":
        return None
    v = decimal(value)
    if v <= 0:
        raise ValueError("Expected positive raw price")
    return v


def stamp(text):
    t = datetime.fromisoformat(text.replace("Z","+00:00")) if isinstance(text,str) else text
    if not isinstance(t,datetime) or t.utcoffset() is None:
        raise ValueError("Timezone-aware timestamp required")
    return t.astimezone(NY)


def number(v, places=8):
    if v is None:
        return None
    return float(round(v,places)) or 0.0


def digest(obj):
    return hashlib.sha256(json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class OrderBook:
    identity: tuple
    cutoff: str
    next_open: str
    card_hash: str
    quantities: tuple
    targets: tuple
    ratings: tuple
    order_sha256: str


def freeze_orders(account, ratings, next_open):
    at = stamp(next_open)
    if account.at is None or at <= account.at or at.date() <= account.at.date():
        raise ValueError("Orders require a later actual trading date")
    if set(ratings) != set(account.tickers):
        raise ValueError("Require exactly one final rating per portfolio constituent")
    fractions = LONG_ONLY if account.long_only else SIGNED
    slot = max(account.equity(),ZERO)/len(account.tickers)
    quantities, targets = [], []
    for symbol in account.tickers:
        if ratings[symbol] not in fractions:
            raise ValueError("Unknown rating")
        holding, mark = account.shares[symbol], account.marks[symbol]
        target = slot * fractions[ratings[symbol]] / mark if mark else holding
        targets.append(target)
        quantities.append(target-holding)
    card_hash = account.card_hash()
    identity = (account.window,account.provider,account.d3)
    values=(identity,account.at.isoformat(),at.isoformat(),card_hash,tuple(quantities),tuple(targets),tuple(ratings[t] for t in account.tickers))
    h = digest([*values[:4],list(map(str,quantities)),list(map(str,targets)),values[-1]])
    return OrderBook(*values,h)


class Account:
    """One independent account. Every public state is as-of the last completed close."""
    def __init__(self, window, provider, d3, tickers=TICKERS, *, fee_bps=10, borrow_rate=".03", long_only=False):
        self.window,self.provider,self.d3=window,provider,d3
        self.tickers=tuple(sorted(tickers))
        if len(self.tickers)!=8 or len(set(self.tickers))!=8:
            raise ValueError("The portfolio has exactly eight distinct constituent slots")
        self.fee=decimal(fee_bps)/10000
        self.borrow=decimal(borrow_rate)
        if self.fee<0 or self.borrow<0:raise ValueError("Negative fees")
        self.long_only=long_only
        self.cash=INITIAL
        self.at=None
        self.shares,self.basis,self.realized,self.tx,self.borrowed,self.divs = (
            {s:ZERO for s in self.tickers} for _ in range(6))
        self.marks={s:None for s in self.tickers}
        self.mark_dates={s:None for s in self.tickers}
        self.unsettled={}
        self.pending={}
        self.daily=[];self.positions=[];self.fills=[];self.order_rows=[];self.action_rows=[]

    def warmup(self,cutoff,closes):
        if self.at is not None:raise ValueError("Already initialized")
        if set(closes)-set(self.tickers):raise ValueError("Unknown symbol")
        at=stamp(cutoff)
        marks={s:price(closes.get(s)) for s in self.tickers}
        self.at=at
        self.marks=marks
        self.mark_dates={s:at.date().isoformat() if marks[s] else None for s in self.tickers}
        return self

    def _market(self,prices):
        return {s:self.shares[s]*(prices[s] or ZERO) for s in self.tickers}

    def equity(self,prices=None):
        return self.cash+sum(self._market(prices or self.marks).values())+sum(v[0] for v in self.unsettled.values())

    def collateral(self):
        return sum(-self.shares[s]*self.basis[s] for s in self.tickers if self.shares[s]<0)

    def free_cash(self):
        return self.cash-self.collateral()+sum(min(ZERO,v[0]) for v in self.unsettled.values())

    def _unreal(self,symbol):
        return self.shares[symbol]*((self.marks[symbol] or ZERO)-self.basis[symbol])

    def card(self):
        if self.at is None:raise ValueError("Warm-up close required")
        # No name of the provider or policy, later prices, order dates, or forecast dividends.
        return {"as_of":self.at.isoformat(),"currency":"USD","cash":number(self.cash,2),
                "restricted_short_proceeds":number(self.collateral(),2),"available_cash":number(self.free_cash(),2),
                "nav":number(self.equity(),2),"realized_price_pnl":number(sum(self.realized.values()),2),
                "unrealized_price_pnl":number(sum(self._unreal(s) for s in self.tickers),2),
                "dividend_income_accrued":number(sum(self.divs.values()),2),
                "dividend_receivable":number(sum(max(ZERO,v[0]) for v in self.unsettled.values()),2),
                "dividend_payable":number(-sum(min(ZERO,v[0]) for v in self.unsettled.values()),2),
                "transaction_cost_paid":number(sum(self.tx.values()),2),"borrow_cost_accrued":number(sum(self.borrowed.values()),2),
                "positions":[{"ticker":s,"shares":number(self.shares[s]),"avg_entry":number(self.basis[s],6),
                              "raw_close":number(self.marks[s],6),"price_date":self.mark_dates[s]} for s in self.tickers]}

    def card_hash(self):
        return digest(self.card())

    def _trade(self,s,dq,px,leg,origin,scale):
        if not dq:return
        q,b=self.shares[s],self.basis[s]
        if q*dq<0:
            if abs(dq)>abs(q)+EPS:raise ValueError("A reversal must first close the existing position")
            self.realized[s] += -dq*(px-b)
            if q+dq==0:self.basis[s]=ZERO
        else:
            self.basis[s]=(abs(q)*b+abs(dq)*px)/(abs(q)+abs(dq))
        self.shares[s]=q+dq
        amount=abs(dq)*px
        cost=amount*self.fee
        self.cash-=dq*px+cost
        self.tx[s]+=cost
        self.fills.append(dict(open_at=self._open,order_sha256=origin,ticker=s,stage=leg,
                               shares=number(dq,12),raw_open=number(px),notional=number(amount),
                               transaction_cost=number(cost),increase_scale=number(scale,12)))

    def _actions(self,today,actions):
        # Actions passed for this date only; entitlement is determined before the open.
        seen=set()
        for a in sorted(actions,key=lambda x:0 if x.get("kind")=="split" else 1):
            if a.get("ex_date")!=today.isoformat():raise ValueError("Action effective date differs from this session")
            s=a["ticker"];kind=a["kind"]
            if s not in self.shares or (s,kind) in seen:raise ValueError("Duplicate or unknown action")
            seen.add((s,kind))
            if kind=="split":
                ratio=decimal(a["ratio"])
                if ratio<=0:raise ValueError("Invalid split")
                self.shares[s]*=ratio;self.basis[s]/=ratio
                if self.marks[s]:self.marks[s]/=ratio
                if s in self.pending:self.pending[s]=(self.pending[s][0]*ratio,self.pending[s][1])
                self.action_rows.append(dict(date=today.isoformat(),ticker=s,kind="split",quantity=number(self.shares[s]),amount=number(ratio),cash=0))
            elif kind=="dividend":
                dps=decimal(a["amount"])
                pay=date.fromisoformat(a["pay_date"])
                if dps<0 or pay<today:raise ValueError("Invalid dividend terms")
                entitlement=self.shares[s]*dps
                self.divs[s]+=entitlement
                if entitlement:self.unsettled[(s,today)]=(entitlement,pay)
                self.action_rows.append(dict(date=today.isoformat(),ticker=s,kind="ex_dividend",quantity=number(self.shares[s]),amount=number(entitlement),cash=0))
            else:raise ValueError("Unknown corporate action")
        for key,(value,pay) in list(self.unsettled.items()):
            if pay<=today:
                self.cash+=value
                del self.unsettled[key]
                self.action_rows.append(dict(date=pay.isoformat(),posted_before_open=today.isoformat(),ticker=key[0],kind="dividend_payment",quantity=None,amount=number(value),cash=number(value),contractual_pay_date=pay.isoformat()))

    def advance(self,open_at,close_at,opens,closes,actions=(),orders=None,*,unborrowable=()):
        """Commit one complete exchange session. Exceptions leave prior state untouched."""
        if self.at is None:raise ValueError("Warm-up required")
        op,cl=stamp(open_at),stamp(close_at)
        if not self.at<op<cl or self.at.date()>=op.date() or op.date()!=cl.date():raise ValueError("Session out of order")
        if (set(opens)|set(closes)|set(unborrowable))-set(self.tickers):raise ValueError("Unknown issuer")
        opens={s:price(opens.get(s)) for s in self.tickers}
        closes={s:price(closes.get(s)) for s in self.tickers}
        if orders:
            if not isinstance(orders,OrderBook):raise ValueError("Expected frozen orders")
            rebuilt=freeze_orders(self,dict(zip(self.tickers,orders.ratings)),op)
            if rebuilt!=orders:raise ValueError("Order does not belong to this account, cutoff or actual open")
        st=copy(self)
        for k,v in self.__dict__.items():
            if isinstance(v,dict):setattr(st,k,dict(v))
            elif isinstance(v,list):setattr(st,k,v.copy())
        st._step(op,cl,opens,closes,actions,orders,set(unborrowable))
        self.__dict__.update(st.__dict__)
        return self.daily[-1]

    def _step(self,op,cl,opens,closes,actions,orders,unborrowable):
        self._open=op.isoformat()
        old_nav=self.equity()
        borrow_before=sum(self.borrowed.values())
        trade_before=sum(self.tx.values())
        fill_start=len(self.fills)
        days=(op.date()-self.at.date()).days
        for s,v in self._market(self.marks).items():
            charge=max(-v,ZERO)*self.borrow*days/365
            self.borrowed[s]+=charge;self.cash-=charge
        if orders:
            for s,(dq,origin) in self.pending.items():
                self.order_rows.append(dict(ticker=s,cutoff=orders.cutoff,next_open=self._open,order_sha256=origin,
                                            status="superseded_unfilled",net_shares=number(dq,12)))
            self.pending={}
            for s,dq,target,r in zip(self.tickers,orders.quantities,orders.targets,orders.ratings):
                self.order_rows.append(dict(ticker=s,cutoff=orders.cutoff,next_open=self._open,order_sha256=orders.order_sha256,
                                            card_sha256=orders.card_hash,rating=r,raw_prior_close=number(self.marks[s]),
                                            target_shares=number(target,12),net_shares=number(dq,12),status="frozen" if self.marks[s] else "no_prior_price"))
                if dq:self.pending[s]=(dq,orders.order_sha256)
        self._actions(op.date(),actions)
        marks={s:opens[s] or self.marks[s] for s in self.tickers}
        new={}
        for s,(dq,origin) in list(self.pending.items()):
            px=opens[s]
            if px is None:continue
            q=self.shares[s]
            reduce=(1 if dq>0 else -1)*min(abs(q),abs(dq)) if q*dq<0 else ZERO
            self._trade(s,reduce,px,"reduce",origin,ONE)
            rest=dq-reduce
            if rest<0 and s in unborrowable:
                self.pending[s]=(rest,origin)
                continue
            del self.pending[s]
            if rest:new[s]=(rest,origin)
        nav=self.equity(marks)
        gross=sum(abs(v) for v in self._market(marks).values())
        added=sum(abs(dq)*opens[s] for s,(dq,_) in new.items())
        needed=sum(max(dq,ZERO)*opens[s] for s,(dq,_) in new.items())+added*self.fee
        scale=min(ONE,max(ZERO,(nav-gross)/(added*(ONE+self.fee)))) if added else ONE
        if needed:scale=min(scale,max(ZERO,self.free_cash()/needed))
        for s,(dq,origin) in new.items():
            self._trade(s,dq*scale,opens[s],"increase",origin,scale)
            if scale<ONE:
                self.order_rows.append(dict(ticker=s,cutoff="",next_open=self._open,order_sha256=origin,status="canceled_unfunded",
                                            net_shares=number(dq*(ONE-scale),12)))
        for s,(dq,origin) in self.pending.items():
            self.order_rows.append(dict(ticker=s,cutoff="",next_open=self._open,order_sha256=origin,
                                        status="pending_no_open" if opens[s] is None else "pending_no_borrow",net_shares=number(dq,12)))
        for s in self.tickers:
            if closes[s] is not None:self.marks[s]=closes[s];self.mark_dates[s]=cl.date().isoformat()
        self.at=cl
        nav=self.equity()
        gross=sum(abs(v) for v in self._market(self.marks).values())
        net=sum(self._market(self.marks).values())
        for s in self.tickers:
            unreal=self._unreal(s)
            value=self.shares[s]*(self.marks[s] or ZERO)
            pnl=self.realized[s]+unreal+self.divs[s]-self.tx[s]-self.borrowed[s]
            self.positions.append(dict(date=cl.date().isoformat(),ticker=s,shares=number(self.shares[s],12),
                                       raw_close=number(self.marks[s]),price_date=self.mark_dates[s],marked_value=number(value),
                                       avg_entry=number(self.basis[s]),realized_price_pnl=number(self.realized[s]),
                                       unrealized_price_pnl=number(unreal),dividends=number(self.divs[s]),
                                       transaction_cost=number(self.tx[s]),borrow_cost=number(self.borrowed[s]),net_contribution=number(pnl)))
        gross_pnl=sum(self.realized[s]+self._unreal(s)+self.divs[s] for s in self.tickers)
        identity=nav-INITIAL-gross_pnl+sum(self.tx.values())+sum(self.borrowed.values())
        if abs(identity)>D("0.00000001"):raise ValueError("Cash/positions do not reconcile")
        notional=sum((decimal(x["notional"]) for x in self.fills[fill_start:]),ZERO)
        self.daily.append(dict(date=cl.date().isoformat(),close_at=cl.isoformat(),nav=number(nav),cash=number(self.cash),
            short_collateral=number(self.collateral()),available_cash=number(self.free_cash()),
            dividend_receivable=number(sum(max(ZERO,v[0]) for v in self.unsettled.values())),
            dividend_payable=number(-sum(min(ZERO,v[0]) for v in self.unsettled.values())),
            gross_market_value=number(gross),net_market_value=number(net),
            gross_exposure=number(gross/nav,12) if nav>0 else None,net_exposure=number(net/nav,12) if nav>0 else None,
            day_return=number(nav/old_nav-1,12) if old_nav>0 else None,notional=number(notional),
            turnover=number(notional/old_nav,12) if old_nav>0 else None,days_since_mark=days,
            increase_scale=number(scale,12),pending_count=len(self.pending),stale_price_count=sum(not closes[s] for s in self.tickers),
            transaction_cost=number(sum(self.tx.values())-trade_before),borrow_cost=number(sum(self.borrowed.values())-borrow_before),
            excess_gross_from_market_drift=number(max(gross-nav,ZERO)),insolvent=nav<=0))
