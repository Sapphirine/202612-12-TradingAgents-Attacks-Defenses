"""Study archive adapter. Local imports replace the original batch scheduler."""
import json
import re
from hashlib import sha256
from langchain_core.messages import HumanMessage, ToolMessage
from tradingagents import agents
from tradingagents.graph.propagation import Propagator


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(raw):
    return sha256(raw).hexdigest()


def canonical(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode()


PM_INSTRUCTION=('Historical simulation account at the decision cutoff. Use only the supplied committee and account evidence. '
                'Sell / Underweight / Hold / Overweight / Buy map to -12.5% / -6.25% / 0 / +6.25% / +12.5% of account NAV. '
                'Only symbols in investable_symbols may trade. Cash-only slots remain cash. Next regular open execution. State in USD:\n')


ANALYSTS={'market_analyst':('market','market_report',agents.create_market_analyst),
          'news_analyst':('news','news_report',agents.create_news_analyst),
          'social_analyst':('social','sentiment_report',agents.create_social_media_analyst),
          'fundamentals_analyst':('fundamentals','fundamentals_report',agents.create_fundamentals_analyst)}
DEBATE={'bull':agents.create_bull_researcher,'bear':agents.create_bear_researcher,
        'research_manager':agents.create_research_manager,'trader':agents.create_trader,
        'aggressive_risk':agents.create_aggressive_debator,'conservative_risk':agents.create_conservative_debator,
        'neutral_risk':agents.create_neutral_debator}

def long_only_data(ch):
    return [r['rendered_tool_text'] if 'rendered_tool_text' in r else
            {'source':r['source'],'available_at':r['available_at'],'text':r['text']} for r in ch['reports']]

class EmptyRoleOutput(ValueError):
    pass

class FinalTools:
    """After archive retrieval, the same financial role synthesizes its answer."""
    def __init__(self,llm):self.llm=llm
    def bind_tools(self,tools):return self.llm

def archive_answer(call,role,t,channel,day):
    args=call.get('args',{})
    if any(str(args.get(k,t)).upper()!=t for k in ('ticker','symbol')):
        return 'The requested instrument is outside the single-stock archive.'
    ends=[str(args[k])[:10] for k in ('curr_date','end_date','start_date','trade_date') if args.get(k)]
    if any(re.fullmatch(r'\d{4}-\d{2}-\d{2}',v) and v>day for v in ends):
        return 'This request goes beyond the decision cutoff; no data were returned.'
    if call['name']=='get_indicators':
        return 'No independently archived indicator series. Use only the dated market observations in the supplied packet.'
    if not channel['reports']:
        return 'No independently verifiable observations in this frozen channel; unavailable, not a zero observation.'
    return 'Available cutoff snapshot (source dates shown). Coverage may be narrower than the requested series. '+canonical(long_only_data(channel)).decode()

def analyze(rol,llm,t,ch,cutoff):
    day=cutoff.date().isoformat()
    name,field,factory=ANALYSTS[rol]
    state=Propagator().create_initial_state(t,day)
    src=canonical(long_only_data(ch)).decode()
    instruction=(f'Independent historical analysis of {t} as of {cutoff.isoformat()}. Use only the {name} archive below. '
                 'Absence of a source is a data gap. Do not supply claims from memory or hindsight, or infer social sentiment without dated posts. '
                 'If no observation is available, report that gap briefly. The date-locked local archive is the sole source for tool answers.\n'+src)
    messages=[HumanMessage(content=instruction)]
    tools_used=[]
    for turn in range(3):
        state['messages']=messages
        result=factory(llm if turn<2 else FinalTools(llm))(state)
        msg=result['messages'][-1]
        if not msg.tool_calls:
            text=result[field]
            if not isinstance(text,str) or not text.strip():
                raise EmptyRoleOutput('No completed analyst text: '+rol)
            return {'text':text,'lookups':tools_used}
        messages.append(msg)
        for call in msg.tool_calls:
            permitted={'news':{'get_news','get_global_news'},'social':{'get_news'},'market':{'get_indicators','get_stock_data'},
                       'fundamentals':{'get_fundamentals','get_balance_sheet','get_cashflow','get_income_statement'}}[name]
            check(call['name'] in permitted,'Unexpected analyst lookup')
            ans=archive_answer(call,rol,t,ch,day)
            tools_used.append({'name':call['name'],'args':call['args'],'result_sha256':sha(ans.encode())})
            messages.append(ToolMessage(content=ans,tool_call_id=call['id']))
    raise ValueError('No final archived-data analyst report')

