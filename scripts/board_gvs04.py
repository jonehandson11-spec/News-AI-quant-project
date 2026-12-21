"""Original GVS 04 features for oil and gold, independent of price or label data.

The frozen calibration rows carry numeric projections and reviewed codes only.
Forward selection checks the receipt and model clock before admitting a vote.
The wire format never includes article text, URLs or evidence strings.
"""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from functools import lru_cache
import gzip
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import unicodedata

VERSION = "gvs-04-clock-and-evidence-1"
SOURCES = ("sina", "bbc", "ft")
FAMILIES = {"oil": ("Brent", "WTI"), "metal": ("GC=F", "GLD")}
CHANNELS = ("supply", "demand", "trade", "stocks", "risk")
DIRECTIONS = ("supply_tight", "supply_ease", "demand_up", "demand_down")
ECON = CHANNELS + ("neutral", "abstain")
TOPICS = {
    "oil": ("EIA-US-commercial-crude", "API-US-crude", "Saudi-Arab-Light-Asia"),
    "metal": ("pce_yoy_pp", "core_pce_yoy_pp", "pce_mom_pp", "core_pce_mom_pp",
              "payroll_early_jobs", "payroll_bloomberg_jobs", "payroll_dow_jones_jobs",
              "unemployment_pp", "hourly_wage_mom_pp", "hourly_wage_yoy_pp", "retail_mom_pp"),
}
H = timedelta(hours=1)
SEED = Path(__file__).with_name("board_gvs04_seed.json.gz")


# The exposure gates, baseline signs and static tags below come directly from
# the frozen studies. The signed market view is replaced by the reviewed vote.

# Source: gvs_oil_rules.py
def _oil_gate():
    def _rx(en, zh):
        # Allow adjacent Chinese text in tickers such as "美国WTI原油".
        return re.compile(r"(?<![a-z])(?:" + en + r")(?![a-z])|" + zh)


    _FOOD = re.compile(
        r"\b(?:olive|palm|vegetable|sunflower|seed|rapeseed|canola|soybean|essential|"
        r"coconut|cooking|edible|engine|motor) oils?\b|食用油|橄榄油|棕榈油|大豆油|菜籽油|精油")
    _BREAK = re.compile(r"[。!;\n]+|(?<!\d)[.,]|[.,](?!\d)|\b(?:but|whereas|while)\b|但是|但|然而")
    _BRENT = _rx(r"brent", r"布伦特|布兰特原油")
    _WTI = _rx(r"wti|west texas intermediate", r"西德克萨斯中质|美油")
    _BARREL = _rx(
        r"oil|crude|petroleum|oilfields?|oilwells?|barrels?|bpd|gasoline|diesel|refiner(?:y|ies)",
        r"原油|石油|油价|油轮|油田|油井|油港|输油|炼油|炼厂|汽油|柴油|成品油|万桶")
    _OPEC = _rx(r"opec", r"欧佩克|石油输出国组织")
    _WORLD = _rx(r"world(?:wide)?|global|international", r"全球|国际原油|国际油")
    _NORTH = _rx(r"north sea|forties|ekofisk|johan sverdrup", r"北海(?:原油|石油|油田|油气)")
    _HUB = _rx(r"cushing|permian(?: basin)?|bakken|keystone(?: xl)?", r"库欣|二叠纪盆地|基石输油")
    _US = _rx(r"us|united states|american|eia|api|gulf coast|texas", r"美国|美方|美原油")
    _SEA = _rx(r"red sea|black sea|suez|bab[- ](?:el|al)[- ]mand[ae]b|persian gulf|"
               r"saudi(?: arabia)?|iran(?:ian)?|iraq(?:i)?|russia(?:n)?|libya(?:n)?|seaborne",
               r"红海|黑海|苏伊士|曼德海峡|波斯湾|沙特|伊朗|伊拉克|俄罗斯|俄油|利比亚|海运")
    _HORMUZ = _rx(r"hormuz", r"霍尔木兹")
    _RESERVE = _rx(r"spr|strategic (?:oil |petroleum |crude )?reserves?", r"战略(?:原油|石油)?储备")
    _QUOTE = _rx(r"prices?|futures?|per barrel|settle[sd]?|dollars?", r"期货|价格|收盘|美元|每桶")
    _EVENT = _rx(
        r"production|output|suppl(?:y|ies)|quota[s]?|exports?|shipments?|flows?|imports?|"
        r"inventor(?:y|ies)|stockpiles?|stocks?|demand|consumption|throughput|runs|"
        r"outages?|disruptions?|shortages?|surplus|pipelines?|terminals?|tanker[s]?|"
        r"traffic|blockade|blocked|closure|shut\w*|clos(?:es?|ed)|halt\w*|reopen\w*|restart\w*|"
        r"oversupply|glut|utilization|sanctions?|embargo|ban|refill\w*|releas\w*|replenish\w*|sale",
        r"产量|产能|[增减停复]产|供应|供给|断供|配额|[进出]口|运输|输油|管道|油轮|航运|通航|"
        r"库存|需求|消费量|加工量|开工率|短缺|过剩|中断|遇袭|封锁|关闭|重开|制裁|禁令|禁运|释放|补充|投放|收储")
    _EQUITY = _rx(r"shares?|equities|dividend[s]?|stock market|production costs?|gas production",
                  r"股价|股票|股市|股息|生产成本|天然气产量")


    _WEIGHTS = {"global": (1., 1.), "sea": (1., 0.75), "Brent": (1., 0.25),
                "WTI": (0.25, 1.), "other": (0.70, 0.70)}


    def _market(s):
        """Resolve the physical market before independently voting on exposure and direction."""
        barrel = _BARREL.search(s)
        north, hub = _NORTH.search(s), _HUB.search(s)
        opec, strait, reserve = _OPEC.search(s), _HORMUZ.search(s), _RESERVE.search(s)
        brent, wti = _BRENT.search(s), _WTI.search(s)
        if not (barrel or opec or strait or reserve or north or hub or wti or brent):
            return None
        if _EQUITY.search(s) or ("oil stocks" in s and not (hub or _US.search(s) or "barrel" in s or "crude" in s)):
            return None
        if brent and not (barrel or _QUOTE.search(s) or north or wti or opec or strait):
            return None  # e.g. a closure in the London borough
        if opec or _WORLD.search(s) or (brent and wti):
            return "global"
        if strait or _SEA.search(s):
            return "global" if wti else "sea"
        if brent or north:
            return "Brent"
        if wti or hub or _US.search(s) or "spr" in s:
            return "WTI"
        return "other"


    # Bind changes to a physical quantity. "Prices fall on supply fears" must
    # never turn into "supply falls". Keep the allowed connectors explicit.
    _UP = r"rise[sn]?|rising|rose|grew|grow[sn]?|jump(?:s|ed)?|climb(?:s|ed)?|surge[sd]?|increase[sd]?|boost(?:s|ed)?|raise[sd]?|gain(?:s|ed)?|rebound(?:s|ed)?|recover(?:s|ed)?|up"
    _DOWN = r"fell|fall(?:s|en|ing)?|cut[s]?|drop(?:s|ped)?|decline[sd]?|reduce[sd]?|decrease[sd]?|loss|lower(?:s|ed)?|weaken(?:s|ed)?|slump(?:s|ed)?|down"
    _MORE = r"增加|增长|上升|上调|提高|扩大|回升|上涨|攀升|反弹|恢复|激增|大增|走强"
    _LESS = r"下降|下滑|缩减|减少|削减|下调|降低|下跌|大减|锐减|暴跌|萎缩|走弱|放缓"
    _SUPPLY = r"production|output|suppl(?:y|ies)|exports?|shipments?|flows?|quotas?"
    _SUPPLY_ZH = r"产量|供给|供应量?|出口量?|配额|输油量"
    _STOCK = r"inventor(?:y|ies)|stockpiles?|stocks?"
    _DEMAND = r"demand|consumption|refinery (?:runs|throughput|utilization)"
    _DEMAND_ZH = r"需求量?|消费量|炼油量|炼厂(?:开工率|加工量)"


    def _change(noun, zh_noun, change, zh_change):
        forward = (rf"(?:{noun}) (?:(?:for|of) (?:crude oil|crude|oil) )?(?:at cushing |in the us )?"
                   rf"(?:(?:has|have|had|is|are|was|were|been|unexpectedly|sharply|further) ){{0,3}}(?:{change})")
        reverse = (rf"(?:{change}) (?:in |to |of )?(?:the |its |their )?"
                   rf"(?:global |us |opec )?(?:crude )?(?:oil |petroleum )?(?:{noun})")
        zh = (rf"(?:{zh_noun})(?:已|同比|环比|意外|大幅|继续|进一步|出现){{0,3}}(?:{zh_change})"
              rf"|(?:{zh_change})(?:其|国内|全球)?(?:原油|石油)?(?:{zh_noun})")
        return _rx(forward + "|" + reverse, zh)


    _TIGHT = (
        _change(_SUPPLY, _SUPPLY_ZH, _DOWN + r"|halt(?:s|ed)?|stop(?:s|ped)?|disrupted|suspend(?:s|ed)?|tighten(?:s|ed)?", _LESS + r"|中断|暂停|停止|收紧|受阻"),
        _change(_STOCK, "库存", _DOWN + r"|draw[s]?|drew down|drawn down", _LESS + r"|去化"),
        _change(_DEMAND, _DEMAND_ZH, _UP + r"|strengthen(?:s|ed)?", _MORE),
        _rx(r"(?:supply|production|pipeline|oilfield) (?:outage[s]?|disruption[s]?|shortage[s]?|shutdown[s]?)|"
            r"oil shortage|refiner(?:y|ies) (?:reopen|restart)(?:s|ed)?", r"减产|断供|供应短缺|油田停产|炼厂复产"),
    )
    _EASE = (
        _change(_SUPPLY, _SUPPLY_ZH, _UP + r"|resume[sd]?|restore[sd]?|restart(?:s|ed)?", _MORE + r"|重启"),
        _change(_STOCK, "库存", _UP + r"|build[s]?|built|built up|swell(?:s|ed)?", _MORE + r"|累积|累库"),
        _change(_DEMAND, _DEMAND_ZH, _DOWN + r"|soften(?:s|ed)?|collapse[sd]?", _LESS),
        _rx(r"oversupply|supply surplus|oil glut|refiner(?:y|ies) (?:outage[s]?|shutdown[s]?|shut[s]?|close[sd]?)",
            r"增产|供应过剩|油田复产|炼厂(?:停产|关闭|停工)"),
    )

    _ROUTE = _rx(r"pipeline[s]?|tankers?|oilfields?|oil terminals?|hormuz", r"输油|管道|油轮|油港|油田|霍尔木兹")
    _POLICY = _rx(r"sanctions?|embargo|export ban|ban on .*?exports?", r"制裁|禁运|出口禁令")
    _SPECIAL = (
        (_ROUTE,
         _rx(r"blockade[sd]?|block(?:s|ed)?|closure|close[sd]?|halt(?:s|ed)?|shut(?:s|down)?|attack(?:s|ed)?|seized", r"封锁|关闭|遭袭|遇袭|被扣|中断|暂停"),
         _rx(r"reopen(?:s|ed)?|restart(?:s|ed)?|resume[sd]?|restored|unblocked", r"重新开放|重开|恢复通航|恢复输油|解封|重启")),
        (_RESERVE,
         _rx(r"refill(?:s|ed)?|replenish(?:es|ed)?|buys?|bought", r"补充|回购|收储"),
         _rx(r"release[sd]?|tap(?:s|ped)?|sale|sold", r"释放|投放|动用|抛储")),
        (_POLICY,
         _rx(r"impose[sd]?|tighten(?:s|ed)?|introduce[sd]?|expand(?:s|ed)?|new|enact(?:s|ed)?", r"实施|加码|加大|出台|新增|加强|收紧"),
         _rx(r"lift(?:s|ed)?|remove[sd]?|ease[sd]?|relax(?:es|ed)?|waive[sd]?|end(?:s|ed)?", r"解除|取消|放宽|放松|撤销")),
    )
    _UNCONFIRMED = _rx(
        r"no|not|never|without|den(?:y|ies|ied)|avert(?:s|ed)?|avoid(?:s|ed)?|unlikely|"
        r"rumou?rs?|risks?|threat\w*|concerns?|fears?|possible|potential|if|unless|"
        r"expect\w*|forecast\w*|outlook|predict\w*|estimate[sd]?|projected|may|could|might|would|"
        r"plan[s]?|planning|weigh[s]?|consider\w*|discuss\w*|propos\w*|unchanged|maintain\w*|"
        r"delay\w*|postpone\w*|cancel\w*|revers\w*|pause[sd]?|calls? for|unwind\w*|expire[sd]?",
        r"未|没有|并非|不会|不再|无意|否认|避免|不存在|传言|传闻|据称|担忧|担心|风险|威胁|"
        r"若|如果|可能|或将|恐将|预计|预期|预测|展望|计划|考虑|讨论|拟|呼吁|维持|不变|推迟|延后|取消减产|暂停[增减]产")
    _FUTURE = _rx(r"will|next (?:week|month|year)|tomorrow|to (?:cut|raise|boost|increase|reduce|drop|rise|fall|release|halt)", r"将|明年|下月|下周|明日")
    _DECIDED = _rx(r"agree[sd]?|decide[sd]?|approve[sd]?|announce[sd]?|vote[sd]?|confirm[sd]?", r"同意|决定|通过|批准|宣布|确认")


    def _signs(s):
        if "?" in s or "n't" in s or _UNCONFIRMED.search(s):
            return set()
        if _FUTURE.search(s) and not _DECIDED.search(s):
            return set()
        signs = set()
        if any(rule.search(s) for rule in _TIGHT):
            signs.add(1.)
        if any(rule.search(s) for rule in _EASE):
            signs.add(-1.)
        for domain, tighter, easier in _SPECIAL:
            if domain.search(s):
                if tighter.search(s):
                    signs.add(1.)
                if easier.search(s):
                    signs.add(-1.)
        return signs


    def score(title: str, body: str, asset: str) -> tuple[float, float]:
        """Use relevance >= THRESHOLD for inclusion. Repetition never adds votes."""
        index = ("Brent", "WTI").index(asset)
        benchmark = (_BRENT, _WTI)[index]
        relevance = 0.
        signs = set()
        for field, prominence in ((title, 1.), (body, 0.8)):
            text = unicodedata.normalize("NFKC", field or "").casefold().replace("’", "'")
            text = re.sub(r"\bu\.s\.(?:a\.)?", "us", text)
            text = re.sub(r"(?<=[一-鿿])[ \t]+(?=[一-鿿])", "", text)
            for clause in _BREAK.split(_FOOD.sub("", text)):
                s = " ".join(clause.split())
                market = _market(s)
                if market is None:
                    continue
                if _EVENT.search(s):
                    relevance = max(relevance, prominence * _WEIGHTS[market][index])
                elif benchmark.search(s) and _QUOTE.search(s):
                    relevance = max(relevance, prominence * 0.60)
                if market not in ("Brent", "WTI") or market == asset:
                    signs.update(_signs(s))
        return relevance, next(iter(signs)) if len(signs) == 1 else 0.

    return score


# Source: gvs_metal_rules.py
def _metal_gate():
    ASSETS = ('GC=F', 'GLD')
    THRESHOLD = 0.50


    def _rx(pattern):
        # Keep English ticker boundaries next to Chinese characters.
        return re.compile(pattern, re.ASCII)


    _TRADITIONAL = str.maketrans('黃價聯儲備實際債購產銀國鷹鴿漲賣強減應進貨現礦買數倫寬縮長預計',
                                 '黄价联储备实际债购产银国鹰鸽涨卖强减应进货现矿买数伦宽缩长预计')
    _ABBREVIATION = _rx(r'\bu\.s\.?(?=\s|$)')
    _INCIDENTAL = _rx(
        r'黄金(?:周|假期|时代|时期|时段|地段|比例|分割|搭档|法则|时间|赛道|股|矿业)|(?:数字|黑)黄金|'
        r'\b(?:black|digital|rose|white) gold\b|\b(?:silver|platinum) bullion\b|'
        r'\bgold[ -](?:medals?|medallists?|cup|standard|rush|coast|glove|plated|'
        r'miners?|mining stocks?|corp|drills?|fields)\b')
    _SENTENCES = _rx(r'[。!！;；\n]+|\.(?=\s|$)|(?<=[?？])')
    _CLAUSES = _rx(r'[,，]|\b(?:but|while|whereas|yet|and)\b|但是|不过|但|然而|而且|与此同时')
    _UNCLEAR = _rx(
        r"[?？]|n't\b|\b(?:no|not|never|without|den(?:y|ies|ied)|unlikely|fails?|failed|less|"
        r"unchanged|whether|if|may|might|could|would|should|will|likely|plans?|rumou?rs?|"
        r"expects?|expected|forecasts?|forecasting|bets?|odds|hopes?|speculation|possible|"
        r"predicts?|predicted|anticipates?|seen|poised|eyes|weighs|urges?|rules? out|ruled out)\b|"
        r'未|没有|否认|无意|并非|不再|不会|不太|不及|不变|不[加降]息|暂停|按兵不动|'
        r'\bto (?:cut|raise|hike|lower|buy|sell)\b|或将|或有|[将或][加降]息|可能|也许|预计|预期|料将|将要|'
        r'计划|考虑|传闻|猜测|押注|概率|如果|若|能否|是否|呼吁')

    _GC = r'(?:\b(?:gc=f|comex gold|gold futures?)\b|纽约金|美黄金|黄金期货|期金|comex黄金)'
    _ETF = r'(?:\b(?:gld|spdr gold(?: shares| trust)?|gold etfs?)\b|黄金etf)'
    _AU = r'(?:\b(?:gold|bullion|xau/?usd)\b|黄金|金价|伦敦金|现货金|购金|金条|金矿产量|金饰需求)'
    _CASH = _rx(
        r'黄金|金价|伦敦金|现货金|购金|金条|金矿产量|金饰需求|\b(?:bullion|xau/?usd|spot gold|'
        r'physical gold|gold (?:prices?|bars?|ounces?|reserves?|market|trading|jewell?ery)|'
        r'price of gold|gold (?:rise[sn]?|rose|fell|falls?|rall(?:y|ies)|climbs?|slips?|'
        r'gains?|drops?|jumps?|slumps?|slides?|edges|trades?|traded|hits?|up|down|steady))\b')
    _FED = _rx(r'\b(?:fed|federal reserve|fomc|powell)\b|美联储|联储局|鲍威尔|联邦公开市场委员会')
    _POLICY = _rx(r'\b(?:rates?|monetary policy|tightening|easing|hawkish|dovish|hikes?|cuts?)\b|'
                  r'利率|货币政策|收紧|宽松|加息|降息|鹰派|鸽派|偏鹰|偏鸽|放鹰|放鸽')
    _YIELDS = (r'(?:\b(?:(?:us(?: \d+[ -](?:year|yr))?(?: government bond)?|treasury|tips) '
               r'(?:real )?yields?|real (?:yields?|rates?)|yields? on (?:us )?treasuries)\b|'
               r'美(?:国)?(?:[一二五十\d]+年期)?(?:国债|债)(?:实际)?收益率|美国实际利率|实际收益率)')
    _USD = r'(?:\b(?:dxy|(?:us )?dollar(?: index)?|(?<!/)usd)\b|美元(?:指数|兑(?:日元|欧元|人民币))?)'
    _USD_TOPIC = _rx(r'美元指数|美元汇率|\b(?:dxy|(?:us )?dollar index|us dollar|(?<!/)usd)\b')
    _US = _rx(r'\b(?:us|united states|american)\b|美国|全美')
    _DATA = _rx(r'\b(?:cpi|pce|consumer price index|inflation|non[ -]?farm(?: payrolls?)?|payrolls)\b|'
                r'通胀|非农|消费(?:者)?价格指数|个人消费支出')

    # Bind changes to the grammatical object. Do not vote on a stray "rises" in
    # a market roundup, or on contemporaneous gold price moves themselves.
    _UP = (r'(?:\b(?:rose|rise[sn]?|rising|higher|gains?|gained|firm(?:s|ed)?|strengthen(?:s|ed)?|'
           r'stronger|jump(?:s|ed)?|surge[sd]?|grew|grows?|increased?|increases|climb(?:s|ed)?|'
           r'rall(?:y|ied|ies)|rebound(?:s|ed)?|expand(?:s|ed)?|up)\b|上升|上行|走高|上涨|走强|升值|反弹|'
           r'增加|增长|上扬|扩大|回升|激增|增强|大涨|攀升|旺盛)')
    _DOWN = (r'(?:\b(?:fell|falls?|falling|lower|decline[sd]?|weaker|weaken(?:s|ed)?|'
             r'dip(?:s|ped)?|drop(?:s|ped)?|slid|slides?|slip(?:s|ped)?|shrank|shrinks?|'
             r'decrease[sd]?|slump(?:s|ed)?|slow(?:s|ed)?|ease[sd]?|plunge[sd]?|down)\b|下降|下行|'
             r'下跌|下滑|走低|走弱|贬值|回落|减少|萎缩|减弱|放缓|大跌|疲软|下挫)')
    _DEMAND = (
        rf'(?:(?:{_AU}|{_ETF}) (?:etf )?(?:demand|purchases?|buying|imports?|holdings?|reserves?)\b|'
        rf'(?:safe[ -]haven )?demand for (?:physical )?{_AU}|'
        rf'(?:{_AU}|{_ETF})(?:的)?(?:投资|避险|实物)?(?:需求|消费量|进口量?|持仓量?|储备|购买量)|购金量?|金饰需求)')
    _SUPPLY = (rf'(?:{_AU} (?:min(?:e|ing) )?(?:supply|production|output)\b|'
               r'黄金(?:供应量?|供给|产量)|金矿产量)')
    _PHYSICAL = _rx(rf'{_DEMAND}|{_SUPPLY}')


    def _changes(subject, up=_UP, down=_DOWN):
        bridge = (r'\s*(?:has |have |is |are |was |were |move[sd]? |turn[sd]? |sharply |further |'
                  r'edges? |edged |slightly |again |同比|环比|继续|持续|显著|进一步|大幅|小幅|明显|再度|已){0,3}')
        return tuple(_rx(rf'{subject}{bridge}{move}|{move} (?:in )?{subject}') for move in (up, down))


    _FLOWS = _changes(_DEMAND)
    _MINING = _changes(_SUPPLY, _UP, rf'(?:{_DOWN}|\b(?:tighten(?:s|ed)?|disrupted|halted)\b|收紧|中断|短缺)')
    _RATES = _changes(_YIELDS)
    _FX = _changes(_USD)
    _BUY = _rx(
        rf'\b(?:bought|buys?|purchased|purchases)\s+(?:\d+(?:\.\d+)? (?:tonnes?|tons?) of )?{_AU}|'
        rf'\b(?:adds? to|added to|boosts?|boosted|increases?|increased) (?:its )?{_DEMAND}|'
        rf'{_ETF}.{{0,18}}\binflows?\b|\binflows? (?:to|into) {_ETF}|'
        r'增持(?:了)?黄金|(?:央行|人行|中国人民银行)(?:连续\d+个月|再度|继续|恢复)?(?:购金(?!量|减少|下降|放缓|下滑)|买入黄金)|'
        rf'{_ETF}.{{0,8}}净?流入')
    _SELL = _rx(
        rf'\b(?:sold|sells?|offloaded)\s+(?:\d+(?:\.\d+)? (?:tonnes?|tons?) of )?{_AU}|'
        rf'\b(?:reduces?|reduced|cuts?|trimmed) (?:its )?{_DEMAND}|'
        rf'{_ETF}.{{0,18}}\boutflows?\b|\boutflows? (?:from|out of) {_ETF}|'
        rf'减持(?:了)?黄金|抛售黄金|卖出黄金|{_ETF}.{{0,8}}净?流出')
    _EASE = _rx(r'\b(?:dovish|(?:cuts?|cutting|lowers?|lowered|slashes?|slashed) (?:interest )?rates?|'
                r'monetary easing|eases policy)\b|降息|下调(?:基准|政策)?利率|鸽派|偏鸽|放鸽|放松货币政策')
    _TIGHTEN = _rx(r'\b(?:hawkish|(?:raises?|raised|hikes?|hiked|lifts?|lifted) (?:interest )?rates?|'
                   r'monetary tightening|tightens policy)\b|加息|上调(?:基准|政策)?利率|鹰派|偏鹰|放鹰|收紧货币政策')

    _FUTURE, _FUND, _GOLD, _YIELD = map(_rx, (_GC, _ETF, _AU, _YIELDS))
    _FOREIGN = _rx(r'\b(?:canadian|australian|new zealand|singapore|hong kong|taiwan) dollar\b|'
                   r'\b(?:japanese|british|german|chinese|uk) (?:treasury|real) (?:yields?|rates?)\b|'
                   r'(?:日本|德国|中国|英国)(?:国债)?实际收益率')
    # Cheap literal screen before the more expensive grammar for unrelated leads.
    _CANDIDATE = _rx(r'金|联储|鲍威尔|美债|美国|美\d|美[一二五十]|美元|实际收益率|全美|'
                     r'gold|bullion|xau|gc=f|gld|fed|fomc|powell|yield|real rate|dollar|dxy|usd|'
                     r'cpi|pce|consumer price|inflation|non[ -]?farm|payrolls')


    def _clause(s):
        """Return headline points for both proxies and each distinct direction."""
        future, fund = bool(_FUTURE.search(s)), bool(_FUND.search(s))
        gold = future or fund or _GOLD.search(s)
        fed = _FED.search(s) and _POLICY.search(s)
        yields = _YIELD.search(s)
        dollar = _USD_TOPIC.search(s) or any(p.search(s) for p in _FX)
        data = _US.search(s) and _DATA.search(s)
        common = 75 if fed or yields or dollar else 60 if data else 0
        up, down = False, False
        if gold:
            up = any(p.search(s) for p in (_FLOWS[0], _MINING[1], _BUY))
            down = any(p.search(s) for p in (_FLOWS[1], _MINING[0], _SELL))
            direct = _CASH.search(s) or _PHYSICAL.search(s) or _BUY.search(s) or _SELL.search(s)
            common = max(common, 90 if direct else 80 if future or fund else 20)
        if fed:
            up |= bool(_EASE.search(s))
            down |= bool(_TIGHTEN.search(s))
        for channel, rules in ((yields, _RATES), (dollar, _FX)):
            if channel:
                up |= bool(rules[1].search(s))
                down |= bool(rules[0].search(s))
        if (up or down) and _UNCLEAR.search(s):
            up = down = False
        return (100 if future else common, 100 if fund else common, up, down)


    @lru_cache(maxsize=32)
    def _both(title, lead):
        gc = gld = 0
        positive = negative = False
        for text, penalty in ((title, 0), (lead, 15)):
            text = unicodedata.normalize('NFKC', text).casefold().replace('’', "'")
            text = text.translate(_TRADITIONAL)
            if not _CANDIDATE.search(text):
                continue
            text = _ABBREVIATION.sub('us', text)
            text = _FOREIGN.sub(' ', _INCIDENTAL.sub(' ', text))
            for sentence in _SENTENCES.split(text):
                for clause in _CLAUSES.split(sentence):
                    if _CANDIDATE.search(clause):
                        a, b, pos, neg = _clause(' '.join(clause.split()))
                        gc, gld = max(gc, a-penalty), max(gld, b-penalty)
                        positive |= pos
                        negative |= neg
        return (gc/100, gld/100), float(positive-negative)


    def score(title, body, asset):
        """Return (relevance, signed pressure) for GC=F or GLD. Zero means abstain."""
        index = ASSETS.index(asset)
        relevance, direction = _both(title, body[:800])
        return relevance[index], direction

    return score


# Source: gvs.py
def _oil_tags():
    ASSETS = ("Brent", "WTI")
    CHANNELS = ["supply_tight", "supply_ease", "demand_up", "demand_down", "risk_up", "risk_down"]
    STATIC = CHANNELS + ["local_exposure", "immediate", "outlook"]
    _OIL = re.compile(
        r"原油|石油|柴油|汽油|油轮|油田|炼厂|炼油|油价|油港|输油|成品油|布伦特|欧佩克|霍尔木兹|"
        r"\b(?:oil|crude|petroleum|brent|wti|gasoline|diesel|refiner(?:y|ies)|opec|hormuz)\b")
    _FOOD = re.compile(r"\b(?:olive|cooking|vegetable|palm|sunflower|seed|essential|soybean|coconut) oils?\b")
    _LOCAL = {
        "Brent": re.compile(r"布伦特|北海油|北海原油|北海石油|\b(?:brent|north sea|forties|ekofisk)\b"),
        "WTI": re.compile(r"库欣|美油|美国原油|美国页岩油|二叠纪盆地|美国能源信息署|"
                          r"\b(?:wti|west texas intermediate|cushing|permian|eia|us crude|u\.s\. crude)\b"),
    }
    _GLOBAL = re.compile(r"全球|国际油|国际原油|欧佩克|霍尔木兹|苏伊士|红海|跨境|石油出口|"
                         r"\b(?:global|worldwide|opec|hormuz|red sea|suez|oil exports?)\b")
    _NEGATION = re.compile(r"并未|没有|尚未|未能|不会|不再|否认|无意|未出现|未发生|"
                           r"\b(?:no|not|never|denies|denied|unlikely|avoids?|averted|without)\b")
    _NOW = re.compile(r"今日|今天|刚刚|即刻|立即|目前|正在|已于|现已|突发|"
                      r"\b(?:now|today|currently|just|immediately|effective immediately|breaking)\b")
    _LATER = re.compile(r"计划|预计|预期|明年|下月|下周|年底|拟于|明天|将于|未来|"
                        r"\b(?:expects?|expected|forecast\w*|outlook|next|plans?|planning|propos\w*|"
                        r"tomorrow|could|may|would|will|projected)\b")
    _SUPPLY = r"(?:产量|产能|供应|供给|出口|输油|运输|管道|production|output|suppl(?:y|ies)|exports?|shipments?|pipeline|flows?)"
    _STOCK = r"(?:库存|inventor(?:y|ies)|stockpiles?|stocks?)"
    _DEMAND = r"(?:需求|消耗量|消费量|demand|consumption)"
    _FALL = r"(?:下跌|下降|减少|缩减|削减|下滑|萎缩|走弱|放缓|减弱|收紧|暴跌|cut(?:s|ting)?\b|fell\b|fall\w*|declin\w*|drop\w*|shrink\w*|weak\w*|reduc\w*|slump\w*|draw\w*|decreas\w*)"
    _RISE = r"(?:增多|增加|扩大|恢复|增长|上升|上调|回升|激增|反弹|旺盛|上涨|累积|\brose\b|\bris(?:e[sd]?|ing|en)\b|jump\w*|grow\w*|grew|build\w*|boost\w*|increas\w*|recov\w*|rebound\w*|surge\w*|resum\w*)"


    def _pair(a, b):
        between = r"[^。！？,，;；.!?]{0,20}"
        return f"(?:{a}{between}{b}|{b}{between}{a})"


    _RULES = {
        "supply_tight": re.compile(_pair(_SUPPLY, _FALL) + "|" + _pair(_STOCK, _FALL)
            + r"|减产|断供|供应中断|暂停出口|停产|暂停输油|出口禁令|供应短缺|\b(?:outage|shortage|supply disruption|export ban|shut(?:down|s down)?|halted)\b"),
        "supply_ease": re.compile(_pair(_SUPPLY, _RISE) + "|" + _pair(_STOCK, _RISE)
            + r"|增产|释放.{0,8}储备|恢复出口|复产|\b(?:resumed|restored|reopens?)\b|"
              r"releas\w*.{0,30}(?:reserve|stockpile)"),
        "demand_up": re.compile(_pair(_DEMAND, _RISE)),
        "demand_down": re.compile(_pair(_DEMAND, _FALL)),
        "risk_up": re.compile(r"封锁|中断|局势升级|运输受阻|制裁加码|加大制裁|关闭海峡|"
                              r"\b(?:blockade|(?<!de-)(?<!de )escalation|disrupt\w*|tighter sanctions|closure)\b"),
        "risk_down": re.compile(r"恢复通航|解封|停火|解除制裁|缓解紧张|局势缓和|"
                                r"\b(?:ceasefire|de-escalation|deescalation|reopen\w*|sanctions relief|truce)\b"),
    }
    _STOP = re.compile(r"(?:[\r\n。！？；;]+|(?<!\bu)(?<!\bu\.s)[.!?]\s+)")


    def _extract(title, body):
        """Keep local cues local. One vote per channel, no frequency weighting."""
        text = unicodedata.normalize("NFKC", title + "\n" + body).casefold()
        evidence = {a: {} for a in ASSETS}
        for sentence in _STOP.split(text):
            s = _FOOD.sub("", sentence.strip())
            anchor = _OIL.search(s)
            if not anchor:
                continue
            local = [asset for asset, rule in _LOCAL.items() if rule.search(s)]
            assets = ASSETS if not local or _GLOBAL.search(s) else local
            fragment = s[max(0, anchor.start()-60):anchor.end()+90]
            hits = {}
            if not _NEGATION.search(s):
                for name, rule in _RULES.items():
                    match = rule.search(s)
                    if match is not None:
                        hits[name] = s[max(0, match.start()-48):match.end()+60]
            for asset in assets:
                seen = evidence[asset]
                if asset in local:
                    seen.setdefault("local_exposure", fragment)
                if not hits and asset not in local:
                    continue
                for field, proof in hits.items():
                    seen.setdefault(field, proof)
                if _NOW.search(s):
                    seen.setdefault("immediate", fragment)
                if _LATER.search(s):
                    seen.setdefault("outlook", fragment)
                # Only a grounded directional channel can be used in a short horizon.
                if not _LATER.search(s) or _NOW.search(s):
                    for field in hits:
                        seen.setdefault("active_" + field, hits[field])
        return evidence

    return _extract, STATIC


# Source: tri_event_gold.py
def _metal_tags():
    def norm(s):
        s=unicodedata.normalize("NFKC",s).casefold().replace("’","'")
        s=re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])","",s)
        return " ".join(s.split())
    USA=r"\bu\.?s\.?\b|\bunited states\b|\btrump\b|washington|white house|美国|美方|白宫|特朗普|川普"
    FED=r"\bfed\b|federal reserve|fomc|美联储"
    FLAGS = ('gold', 'fed_rates', 'us_yields', 'usd', 'us_release',
             'easing', 'tightening', 'metal_up', 'metal_down', 'haven')
    IGNORE = re.compile(r'黄金周|黄金假期|黄金时段|黄金时代|数字黄金|黑黄金|黄金地段|'
                        r'\bgold (?:medals?|cup|rush|drills?|corp|miners?|mines?|mining)\b|'
                        r'\bg/t\b|digital gold')
    GOLD = r'黃金|黄金|金价|金價|伦敦金|现货金|购金|\b(?:bullion|gold|xauusd)\b'
    RATE = r'利率|加息|降息|货币政策|\brates?\b|monetary policy'
    YIELD = r'美债收益率|美国[^。；]{0,20}国债收益率|\btreasur(?:y|ies)\b.{0,30}\byields?\b'
    USD = r'美元指数|美元走|美元升值|美元贬值|\bdxy\b|\bdollar index\b|\b(?:stronger|weaker) dollar\b'
    RELEASE = r'\b(?:cpi|pce|non-?farm|payrolls)\b|非农|消费(?:者)?价格指数|个人消费支出'
    UP = r'上涨|反弹|走强|走高|上升|升值|攀升|增加|增持|购金|\b(?:rises?|rose|gains?|rallies|rallied|stronger|higher|buys?)\b'
    DOWN = r'下跌|承压|走弱|走低|下降|贬值|回落|减持|抛售|\b(?:falls?|fell|drops?|weaker|lower|slides?|sells?)\b'


    def extract(title, body):
        """Use title and at most 800 lead characters. No labels or corpus scores."""
        lead = IGNORE.sub('', norm(title + '。' + body[:800]))
        sentences = re.split(r'[。！？；;!?\n]|\.(?=\s+[a-z])', lead)
        flags = dict.fromkeys(FLAGS, 0)
        for s in sentences:
            has = lambda p: bool(re.search(p, s))
            metal, fed = has(GOLD), has(FED) and has(RATE)
            yields, dollar = has(YIELD), has(USD)
            release = has(USA) and has(RELEASE)
            if not any((metal, fed, yields, dollar, release)):
                continue
            up, down = has(UP), has(DOWN)
            cut = fed and has(r'降息|rate cuts?|cuts? (?:interest )?rates?')
            hike = fed and has(r'加息|rate hikes?|(?:raises?|hikes?) (?:interest )?rates?')
            linked = yields or dollar
            # Avoid assigning a general rise/fall in a multi-asset paragraph to gold.
            vals = (metal, fed, yields, dollar, release,
                    cut or (linked and down and not up),
                    hike or (linked and up and not down),
                    metal and not linked and up and not down,
                    metal and not linked and down and not up,
                    has(r'避险|safe[ -]haven'))
            for key, value in zip(FLAGS, vals, strict=True):
                flags[key] |= int(value)
        if not any(flags.values()):
            return None
        pos = flags['easing'] + flags['metal_up']
        neg = flags['tightening'] + flags['metal_down']
        pressure = (pos-neg)/(pos+neg) if pos+neg else None
        return tuple(flags.values()), pressure

    return extract, FLAGS


_OIL, _METAL = _oil_gate(), _metal_gate()
_OIL_TAGS, OIL_STATIC = _oil_tags()
_METAL_TAGS, METAL_STATIC = _metal_tags()
_FIELDS = frozenset("v kind source key headline published revision captured received history assets review".split())


def _dt(x):
    if isinstance(x, str):
        x = datetime.fromisoformat(x)
    if not isinstance(x, datetime) or x.utcoffset() is None:
        raise ValueError("An explicit news timezone is required")
    return x.astimezone(timezone.utc)


def _utc(x):
    return _dt(x).isoformat().replace("+00:00", "Z")


def _check(valid):
    if not valid:
        raise ValueError("Invalid GVS 04 projection or receipt")


def _sha(value):
    return sha256(value.encode("utf-8")).hexdigest()


def classify(source, title, body, published, received, key, history=False, *, revision=None, captured=None):
    """Apply the original exposure gates once per family before model review.

    The return value contains only the anonymous input projection. The caller
    attaches the matching, validated receipt in the review field or leaves it
    null. Neither the old lexical sign nor missing coverage counts as a review.
    """
    _check(isinstance(title, str) and title.strip() and isinstance(body, str) and body.strip())
    p, clock = _dt(published), _dt(received)
    capture = _dt(captured) if captured is not None else clock
    rev = _dt(revision) if revision is not None else p
    _check(p <= rev <= clock and p <= capture <= clock)
    headline = re.sub(r"\W+", "", unicodedata.normalize("NFKC", title).casefold()) or key
    out = []
    for kind, gate in (("oil", _OIL), ("metal", _METAL)):
        scores = {a: gate(title, body, a) for a in FAMILIES[kind]}
        keep = {a: [w, sign] for a, (w, sign) in scores.items() if w >= .5}
        if not keep:
            continue
        if kind == "oil":
            evidence = _OIL_TAGS(title, body)
            for asset in keep:
                keep[asset].extend(int(f in evidence[asset]) for f in OIL_STATIC)
        else:
            flags = _METAL_TAGS(title, body)
            for asset in keep:
                keep[asset].extend(flags[0] if flags else (0,) * len(METAL_STATIC))
        row = dict(v=VERSION, kind=kind, source=source, key=key, headline=_sha(headline),
                   published=_utc(p), revision=_utc(rev), captured=_utc(capture),
                   received=_utc(clock), history=history, assets=keep, review=None)
        validate(row)
        out.append(row)
    return out


def _public_fields(row):
    _check(row["v"] == VERSION and row["kind"] in FAMILIES and row["source"] in SOURCES)
    _check(type(row["history"]) is bool and re.fullmatch(r"[a-f0-9]{32}(?:[a-f0-9]{32})?", row["key"]))
    _check(re.fullmatch(r"[a-f0-9]{64}", row["headline"]))
    _check(isinstance(row["assets"], dict) and row["assets"])
    width = 11 if row["kind"] == "oil" else 12
    for a, vec in row["assets"].items():
        _check(a in FAMILIES[row["kind"]] and type(vec) is list and len(vec) == width
               and all(type(x) in (float, int) for x in vec)
               and .5 <= vec[0] <= 1 and vec[1] in (-1, 0, 1)
               and all(x in (0, 1) for x in vec[2:]))


def validate(row):
    """Reject arbitrary fields and unaudited receipts in a new public batch."""
    _check(set(row) == _FIELDS and row["source"] in ("sina", "bbc"))
    _public_fields(row)
    for k in ("published", "revision", "captured", "received"):
        _check(isinstance(row[k], str) and row[k] == _utc(row[k]))
    p, end = _dt(row["published"]), _dt(row["received"])
    _check(p <= _dt(row["revision"]) <= end and p <= _dt(row["captured"]) <= end)
    if row["review"] is not None:
        from scripts import board_llm
        board_llm.validate(row["review"], row["kind"], row["key"], row["source"],
                           row["published"], row["received"], row["history"])
        validate_events(row["review"])


def validate_events(review):
    """Only dated, attributable, unit-specific oil announcements may pair.

    The private reader checks the exact supporting passage. Only its location
    and digest are allowed in the public record. A recap or a revision cannot
    substitute for the independent expectation or the initial print.
    """
    records = review.get("events", [])
    _check(isinstance(records, list))
    if not records:
        return True
    _check(review["rubric"] == "oil-physical-v1")
    fields = {"topic", "period", "role", "unit", "basis", "value", "release",
              "previous", "revision", "bounds", "evidence_sha256"}
    seen = set()
    for r in records:
        _check(type(r) is dict and set(r) == fields)
        _check(r["topic"] in TOPICS["oil"] and r["role"] in ("prior", "actual", "recap", "revision"))
        monthly = r["topic"] == TOPICS["oil"][2]
        _check(r["unit"] == ("USD/bbl" if monthly else "million bbl"))
        _check(r["basis"] == ("monthly change in differential" if monthly else "weekly stock change"))
        fmt = "%Y-%m" if monthly else "%Y-%m-%d"
        _check(datetime.strptime(r["period"], fmt).strftime(fmt) == r["period"])
        for field in ("value", "previous", "revision"):
            n = r[field]
            _check((field != "value" and n is None) or (type(n) in (float, int) and math.isfinite(n)))
        pos = r["bounds"]
        _check(isinstance(pos, list) and len(pos) == 2 and all(type(i) is int for i in pos)
               and 0 <= pos[0] and 8 <= pos[1]-pos[0] <= 160)
        _check(re.fullmatch(r"[a-f0-9]{64}", r["evidence_sha256"]))
        release = _dt(r["release"])
        tag = r["topic"], r["period"], release, r["role"]
        _check(tag not in seen)
        seen.add(tag)
        if r["role"] == "prior":
            _check(not review["historical_only"] and max(_dt(review[k]) for k in
                   ("published_utc", "scored_utc", "semantic_available_utc")) < release)
        else:
            _check(release <= _dt(review["published_utc"]))
    return True


SEED_SHA256 = "40de537eb55bc26be963128196ee689326728199b547356b35edc67322dee079"


@lru_cache(maxsize=1)
def _payload():
    raw = gzip.decompress(SEED.read_bytes())
    _check(sha256(raw).hexdigest() == SEED_SHA256)
    return raw


def load_seed():
    """Frozen, independently checked 456 oil and 515 gold judgments."""
    obj = json.loads(_payload())
    _check(obj["version"] == VERSION and len(obj["rows"]) == 971)
    return obj["rows"]


def _fingerprint(row):
    return _sha(json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False))


@lru_cache(maxsize=1)
def _frozen():
    return frozenset(_fingerprint(r) for r in load_seed())


class Index:
    def __init__(self, rows):
        groups = defaultdict(list)
        self.editions = {}
        self.events = []
        for r in rows:
            if "frozen" in r:
                _check(_fingerprint(r) in _frozen())
            else:
                validate(r)
            identity = (r["kind"], r["key"])
            _check(identity not in self.editions)
            self.editions[identity] = r
            pub = _dt(r["published"])
            rec = r["review"]
            if (rec and rec.get("events") and not r["history"] and pub == _dt(r["revision"])):
                ready = max(pub, _dt(r["received"]), _dt(rec["semantic_available_utc"]), _dt(rec["scored_utc"]))
                self.events.append((ready, r["key"], r))
            for asset in r["assets"]:
                groups[asset, r["source"]].append((pub, r["key"], r))
        self.events.sort()
        self.groups = {}
        for k, group in groups.items():
            group.sort()
            self.groups[k] = [x[0] for x in group], group

    def surprises(self, cut, allowed):
        forecasts, first, gaps = {}, set(), {}
        for at, key, r in self.events:
            if at > cut:
                break
            if r["source"] not in allowed:
                continue
            for event in r["review"]["events"]:
                release = _dt(event["release"])
                pair = event["topic"], event["period"], event["unit"], event["basis"], release
                if event["role"] == "prior" and at < release:
                    forecasts[pair] = (key, r["headline"], event["value"])
                if event["role"] != "actual" or pair in first:
                    continue
                first.add(pair)
                if pair in forecasts:
                    prior, title, expected = forecasts[pair]
                    if prior != key and title != r["headline"]:
                        gaps.setdefault(key, []).append((event["topic"], event["value"] - expected))
        return gaps

    def select(self, asset, source, cut, live):
        times, records = self.groups.get((asset, source), ([], []))
        winners = {}
        for pub, key, r in records[bisect_right(times, cut-6*H):bisect_right(times, cut)]:
            if _dt(r["revision"]) > cut:
                continue
            if live and (r["history"] or not r["received"] or _dt(r["received"]) > cut):
                continue
            # Group by source and normalized title. Never use an unseen edition
            # to suppress an earlier vote or count a backfill as a new event.
            winners[r["headline"]] = (pub, key, r)
        for pub, key, r in winners.values():
            w, baseline, *flags = r["assets"][asset]
            review = r["review"]
            if live and review and (review["historical_only"] or
                                    max(_dt(review[k]) for k in ("scored_utc", "semantic_available_utc")) > cut):
                review = None
            yield pub, w, flags, baseline, review, r


def index(rows):
    return Index(rows)


def _split(items, cut, width):
    """The original heat_split arm for GVS 03 controls and the metal family."""
    directional = [e for e in items if e[3]]
    neutral = [e for e in items if not e[3]]
    heat = [math.fsum(e[1] for e in neutral if e[0] > cut-lag) for lag in (H, 6*H)]
    if not directional:
        return [0., 0.] + [math.nan] * (width-2) + heat
    total = math.fsum(e[1] for e in directional)
    hot = math.fsum(e[1] for e in directional if e[0] > cut-H)
    flags = [math.fsum(e[2][j]*e[1] for e in directional)/total for j in range(width-7)]
    age = math.fsum(((cut-e[0]).total_seconds()/60)*e[1] for e in directional)/total
    net = []
    for lag in (H, 6*H):
        votes = [e for e in directional if e[0] > cut-lag]
        net.append(math.fsum(e[3]*e[1] for e in votes)/math.fsum(e[1] for e in votes)
                   if votes else math.nan)
    return [hot, total, *flags, age, hot/total, 1., *net, *heat]


def _independent(items, cut):
    """Oil exposure, age and counts are independent of directional judgments."""
    hot = [e for e in items if e[0] > cut-H]
    mass = math.fsum(e[1] for e in items)
    recent = math.fsum(e[1] for e in hot)
    tags = [math.fsum(e[1]*e[2][j] for e in items) for j in range(len(OIL_STATIC))]
    age = math.fsum(e[1]*(cut-e[0]).total_seconds()/60 for e in items)/mass if mass else math.nan
    return [recent, mass, *tags, age, recent/mass if mass else math.nan, 1. if mass else math.nan,
            math.fsum(e[3]*e[1] for e in hot), math.fsum(e[3]*e[1] for e in items),
            len(hot), len(items)]


def _economics(items):
    return [math.fsum(e[1] for e in items if e[4] and
                      (tag in e[4]["channel"].split("+") if tag in CHANNELS else e[4]["decision"] == tag))
            for tag in ECON]


def _reviewed(items, oil):
    for pub, weight, flags, old, r, row in items:
        if not r:
            continue
        if oil:
            flags = [r["vector"][k] for k in DIRECTIONS] + flags[4:]
        yield pub, weight, flags, float(r["vector"]["signed"]), r, row


def _gaps(ix, docs, kind, asset, cut, allowed):
    # Only independently matched prior/actual pairs. The frozen gold study
    # applies each surprise at its first eligible cutoff per instrument.
    out = [math.nan] * len(TOPICS[kind])
    pairs = ix.surprises(cut, allowed) if kind == "oil" else {}
    seen = set()
    for event in docs:
        for topic, value in pairs.get(event["key"], ()):
            j = TOPICS[kind].index(topic)
            # Concurrent periods cannot be collapsed into one physical figure.
            out[j] = value if j not in seen else math.nan
            seen.add(j)
        for record in event.get("releases", ()):
            prior = ix.editions.get((kind, record["prior"]))
            if not prior or prior["source"] not in allowed:
                continue
            _check(_dt(prior["published"]) < _dt(record["at"]) <= _dt(event["published"]) <= cut)
            if record["first"] is not None and record["first"].get(asset) != _utc(cut):
                continue
            j = TOPICS[kind].index(record["topic"])
            _check(math.isnan(out[j]))
            out[j] = round(record["actual"] - record["expected"], 6)
    return out


def features(ix, asset, cut, live=False, mask="sina,bbc,ft"):
    """GVS 04 columns excluding market data. The strict arm requires complete.

    Sources retain fixed positions. Use m11/layers before surprises, m15/prior
    after them. An incomplete judgment ledger cannot emit a full LLM vector.
    Empty windows retain the original no-news representation.
    """
    if not isinstance(ix, Index):
        ix = index(ix)
    cut = _dt(cut)
    kind = next((name for name, assets in FAMILIES.items() if asset in assets), None)
    if kind is None:
        raise ValueError("No frozen GVS 04 definition for this asset")
    oil = kind == "oil"
    allowed = set(mask.split(",") if isinstance(mask, str) else mask)
    if allowed == {"price"}:
        allowed = set()
    _check(allowed.issubset(SOURCES))
    counts, docs, reviewed = {}, [], 0
    out = dict(rule=[], all=[], dec_all=[], dec_rule=[], layers=[])
    for source in SOURCES:
        items = list(ix.select(asset, source, cut, live)) if source in allowed else []
        counts[source] = len(items)
        docs.extend(e[-1] for e in items)
        scored = list(_reviewed(items, oil))
        reviewed += len(scored)
        width = 16 if oil else 17
        out["rule"] += _split(items, cut, width)
        arm = _split(scored, cut, width)
        out["all"] += arm
        if oil:
            out["dec_rule"] += _independent(items, cut)
            adjusted = _independent(scored, cut)
            out["dec_all"] += adjusted
            out["layers"] += adjusted + _economics(scored)
        else:
            out["layers"] += arm
    out["prior"] = out["layers"] + _gaps(ix, docs, kind, asset, cut, allowed)
    if reviewed < len(docs):
        for arm in ("prior", "layers", "all", "dec_all"):
            out[arm] = [math.nan] * len(out[arm])
    return dict(**out, n=len(docs), reviewed=reviewed, complete=bool(docs) and reviewed == len(docs),
                by_source=counts, ft=counts["ft"])


def vector(news, asset, cut, mask="sina,bbc", live=False):
    data = features(news, asset, cut, live=live, mask=mask)
    return data["prior"], data["n"], data["reviewed"]
