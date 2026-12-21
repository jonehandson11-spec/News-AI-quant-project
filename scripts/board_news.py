"""Versioned numeric projections of public Sina and BBC reports for research.

The live and historical lanes stay distinct. Only bounded per-asset signals,
fingerprints and UTC clocks persist. Rules are bilingual evidence proxies.
A historical publication replay cannot represent a timestamped forecast.
"""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path
import gzip
import json
import re
import unicodedata

VERSION = "dual-text-v1"
SEED = Path(__file__).with_name("board_news_seed.json.gz")
HOUR = timedelta(hours=1)
UTC = timezone.utc


def _oil_rules():
    """Adapt oil-physical-v1, separating production, demand, stocks and risk."""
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

    def score(title, lead):
        weights = [0., 0.]
        signals = [[set() for _ in range(4)] for _ in weights]
        for field, prominence in ((title, 1.), (lead, .8)):
            text = re.sub(r"\bu\.s\.(?:a\.)?", "us", field.casefold())
            text = re.sub(r"(?<=[一-鿿])[ \t]+(?=[一-鿿])", "", text)
            for clause in _BREAK.split(_FOOD.sub("", text)):
                s = " ".join(clause.split())
                market = _market(s)
                if market is None:
                    continue
                votes = [set() for _ in range(4)]
                uncertain = ("?" in s or "n't" in s or _UNCONFIRMED.search(s)
                             or (_FUTURE.search(s) and not _DECIDED.search(s)))
                # Export growth on its own has no crude direction.
                if not uncertain and not (("出口" in s or "export" in s)
                                          and not re.search(r"原油出口|石油出口|原油的出口|(?:crude|oil|petroleum) exports?", s)):
                    for sign, rules in ((1, _TIGHT), (-1, _EASE)):
                        for channel, rule in zip((0, 2, 1, 0), rules):
                            if rule.search(s):
                                votes[channel].add(sign)
                    for i, (domain, tight, ease) in enumerate(_SPECIAL):
                        if domain.search(s):
                            if tight.search(s):
                                votes[2 if i == 1 else 3].add(1)
                            if ease.search(s):
                                votes[2 if i == 1 else 3].add(-1)
                for j, (asset, benchmark) in enumerate((("Brent", _BRENT), ("WTI", _WTI))):
                    if _EVENT.search(s):
                        weights[j] = max(weights[j], prominence * _WEIGHTS[market][j])
                    elif benchmark.search(s) and _QUOTE.search(s):
                        weights[j] = max(weights[j], prominence * .6)
                    if market not in ("Brent", "WTI") or market == asset:
                        for dst, src in zip(signals[j], votes):
                            dst.update(src)
        return {asset: _vector(weights[j], signals[j]) for j, asset in enumerate(("Brent", "WTI"))
                if weights[j] >= .5}

    return score


def _metal_rules():
    """Adapt gvs-metal-text-v1 with separate physical and financing channels."""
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

    def score(title, lead):
        weights = [0, 0]
        signals = [set() for _ in range(4)]
        for field, penalty in ((title, 0), (lead[:800], 15)):
            text = field.casefold().translate(_TRADITIONAL)
            if not _CANDIDATE.search(text):
                continue
            text = _FOREIGN.sub(" ", _INCIDENTAL.sub(" ", _ABBREVIATION.sub("us", text)))
            for sentence in _SENTENCES.split(text):
                for clause in _CLAUSES.split(sentence):
                    s = " ".join(clause.split())
                    if not _CANDIDATE.search(s):
                        continue
                    a, b, pos, neg = _clause(s)
                    weights[0], weights[1] = max(weights[0], a-penalty), max(weights[1], b-penalty)
                    # Keep conflict as abstention within each clause.
                    if pos == neg:
                        continue
                    channel = (0 if any(p.search(s) for p in _MINING) else
                               1 if _PHYSICAL.search(s) or _BUY.search(s) or _SELL.search(s) else 3)
                    signals[channel].add(1 if pos else -1)
        return {asset: _vector(weights[j]/100, signals) for j, asset in enumerate(("GC=F", "GLD"))
                if weights[j] >= 50}

    return score


def _vector(weight, channels):
    # Disagreement leaves heat intact and yields no signed vote.
    def sign(votes):
        return next(iter(votes)) if len(votes) == 1 else 0
    return [round(weight, 3), sign(set().union(*channels)), *map(sign, channels)]


_oil, _metal = _oil_rules(), _metal_rules()

# Original 15-company alias map and its nine-name extension. Exclude affiliates.
RULES = {
    "XOM": (r"Exxon(?:\s*Mobil)?(?!\s+Valdez)", r"埃克森(?:美孚)?"),
    "SHEL": (r"(?:Royal Dutch Shell|(?-i:Shell|SHELL) (?:plc|Oil Company|CEO|chief executive|in talks))", r"壳牌|殼牌"),
    "EOG": (r"EOG Resources", r"EOG\s*资源|EOG\s*資源"),
    "CNQ.TO": (r"(?-i:Canadian Natural Resources|CANADIAN NATURAL RESOURCES)(?: Limited)?|(?-i:Canadian Natural|CANADIAN NATURAL)(?=['’]s.{0,55}\b(?:takeover|acquisition|profit|earnings)\b)",
               r"加拿大自然资(?:源公司|源有限公司)|加拿大自然資源公司"),
    "0883.HK": (r"CNOOC(?: Limited)?", r"中国海洋石油|中國海洋石油|中国海油|中國海油|中海油"),
    "2222.SR": (r"Saudi Arabian Oil Company|(?:Saudi )?Aramco", r"沙特阿美|沙特阿拉伯国家石油公司|沙特阿拉伯國家石油公司"),
    "PAA": (r"Plains All American(?: Pipeline)?", r"普莱恩斯全美管道"),
    "DHT": (r"DHT Holdings", r"DHT\s*控股"),
    "STNG": (r"Scorpio Tankers", r"天蝎油轮|天蠍油輪"),
    "VLO": (r"Valero Energy|Valero(?=\s+(?:profit|earnings|refinery|refineries|CEO)\b)", r"瓦莱罗能源|瓦萊羅能源"),
    "MPC": (r"Marathon Petroleum", r"马拉松石油公司|馬拉松石油公司|马拉松原油公司"),
    "0386.HK": (r"Sinopec(?: Corp)?|China Petroleum (?:&|and) Chemical Corporation", r"中国石化|中國石化|中石化|中国石油化工|中國石油化工"),
    "SLB": (r"Schlumberger|SLB Limited", r"斯伦贝谢|斯倫貝謝"),
    "ATD.TO": (r"(?:Alimentation )?Couche[- ]Tard", r"(?!)"),
    "0857.HK": (r"PetroChina(?: Company Limited)?", r"中国石油天然气股份(?:有限公司)?|中國石油天然氣股份(?:有限公司)?|中国石油股份|中國石油股份"),
}
EXCLUSIONS = {
    "0883.HK": r"中海油服|中海油田|CNOOC Oilfield Services",
    "0386.HK": r"中石化冠德|中石化油服|中石化炼化工程|中石化煉化工程|上海石化|Sinopec (?:Kantons|Engineering|Shanghai|Oilfield)",
    "2222.SR": r"\b(?:Formula One|F1|Aston Martin|golf)\b",
    "CNQ.TO": r"Canadian Natural Resources (?:Minister|Ministry|Department|sector|policy)",
}
PATTERNS = {ticker: re.compile(r"(?<![a-z0-9])(?:"+en+r")(?![a-z0-9])|(?:"+zh+r")", re.I)
            for ticker,(en,zh) in RULES.items()}
EXTRA = {
    'CVX':r'\bChevron\b|雪佛龙|雪佛龍',
    'COP':r'\bConocoPhillips\b|康菲石油|康菲公司',
    'OXY':r'\bOccidental Petroleum\b|西方石油公司|西方石油集团',
    'PSX':r'\bPhillips 66\b|菲利普斯\s*66|菲利普\s*66',
    'KMI':r'\bKinder Morgan\b|金德摩根|金德尔摩根',
    'HAL':r'\bHalliburton\b|哈里伯顿|哈利伯顿|哈里伯頓',
    'EQNR':r'\bEquinor\b|挪威国家石油公司|挪威能源公司Equinor',
    'TTE':r'\bTotalEnergies\b|道达尔能源|道達爾能源',
    'BP':r'\bBP (?:plc|CEO|oil|shares|energy)\b|\bBritish Petroleum\b|英国石油公司|英國石油公司',
}
PATTERNS.update({s: re.compile(r, re.IGNORECASE) for s, r in EXTRA.items()})
ASSETS = frozenset(PATTERNS) | {"Brent", "WTI", "GC=F", "GLD"}
_UP = re.compile(r"盈利增长|利润增长|回购|上调指引|中标|签约|扭亏|增产|产量增加|"
                 r"\b(?:beats? estimates|buybacks?|wins? contract|dividend hike|raises? guidance|"
                 r"profit(?:s)? (?:rise[s]?|rose)|increases? (?:oil )?output)\b", re.I)
_DOWN = re.compile(r"利润下降|事故|下调指引|制裁|暴利税|停产|亏损|裁员|产量下滑|"
                   r"\b(?:misses estimates|cuts? guidance|profit(?:s)? (?:fall[s]?|fell)|loss|spill|"
                   r"sanctions?|outage|fire|windfall tax)\b", re.I)
_UNCLEAR = re.compile(r"未|没有|否认|预计|预期|可能|或将|考虑|传闻|"
                      r"\b(?:no|not|never|may|could|might|denies|forecasts?|expects?|plans?)\b", re.I)


def _issuers(title, lead):
    signs = defaultdict(set)
    weights = {}
    for field, relevance in ((title, 1.), (lead, .7)):
        for sentence in re.split(r"[。！？\n]+|[!?.]\s+", field):
            names = [s for s, p in PATTERNS.items() if p.search(sentence)
                     and not (s in EXCLUSIONS and re.search(EXCLUSIONS[s], sentence, re.I))]
            for name in names:
                weights[name] = max(weights.get(name, 0.), relevance)
            if len(names) == 1 and not _UNCLEAR.search(sentence):
                if _UP.search(sentence):
                    signs[names[0]].add(1)
                if _DOWN.search(sentence):
                    signs[names[0]].add(-1)
    return {name: [w, sum(signs[name]), 0, 0, 0, 0] for name, w in weights.items()}


def _time(ts):
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")) if isinstance(ts, str) else ts
    if not isinstance(dt, datetime) or dt.utcoffset() is None:
        raise ValueError("Timezone-aware news timestamp required")
    return dt.astimezone(UTC)


def _stamp(dt):
    # Never round a receipt or score down across a model cutoff.
    if dt.microsecond:
        dt += timedelta(seconds=1)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _digest(*parts):
    return sha256(("\x00".join((VERSION, *parts))).encode()).hexdigest()[:32]


def _norm(text):
    return unicodedata.normalize("NFKC", text).strip().replace("’", "'")


def _record(row, history, received):
    src = row["source"]
    if src not in ("sina", "bbc"):
        raise ValueError("Unexpected source")
    title = _norm(row["title"])
    text = _norm(row["content"])
    if not title or not text or not row["url"] or "\ufffd" in title + text:
        raise ValueError("Missing or invalid content")
    pub, cap = _time(row["publish_time"]), _time(row["crawl_time"])
    rev = _time(row.get("updated_time") or pub)
    if not pub <= rev <= cap <= received:
        raise ValueError("Out-of-order news clock")
    lead = text[:3500]
    scores = {**_oil(title, lead), **_metal(title, lead), **_issuers(title, text)}
    source_id = _digest("item", src, row["url"].strip())
    body_key = _digest("body", re.sub(r"\W+", "", text.casefold()))
    headline = _digest("headline", re.sub(r"\W+", "", title.casefold()))
    version = _digest("edition", source_id, headline, body_key, _stamp(rev))
    return dict(v=VERSION, key=version, item=source_id, headline=headline, body=body_key,
                source=src, published=_stamp(pub), captured=_stamp(cap), revision=_stamp(rev),
                received=_stamp(received), history=history, scores=scores)


_FIELDS = frozenset("v key item headline body source published captured revision received history scores ready".split())


def validate(row):
    """Fail closed before carrying prior state into another public run."""
    if (set(row) != _FIELDS or row["v"] != VERSION or row["source"] not in ("sina", "bbc")
            or type(row["history"]) is not bool
            or not all(re.fullmatch(r"[a-f0-9]{32}", row[k]) for k in ("key", "item", "headline", "body"))):
        raise ValueError("Invalid public news projection")
    clocks = []
    for key in ("published", "revision", "captured", "received", "ready"):
        value = row[key]
        if not re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", value):
            raise ValueError("Invalid timestamp")
        clocks.append(_time(value))
    if clocks != sorted(clocks):
        raise ValueError("News clock order")
    if type(row["scores"]) is not dict:
        raise ValueError("Invalid scores")
    for asset, vec in row["scores"].items():
        if (asset not in ASSETS or not isinstance(vec, list) or len(vec) != 6
                or not all(type(v) in (float, int) for v in vec) or not .5 <= vec[0] <= 1
                or not all(v in (-1, 0, 1) for v in vec[1:])):
            raise ValueError("Invalid news score")


def load_seed():
    obj = json.loads(gzip.decompress(SEED.read_bytes()))
    if obj["version"] != VERSION or set(obj) != {"version", "rows"}:
        raise ValueError("Seed schema")
    return merge(obj["rows"], [], [], datetime.now(UTC))


def merge(previous, live, history, at):
    """Derive aggregates in memory. Never return raw article material."""
    received = _time(at)
    editions, items = {}, {}
    for old in previous:
        validate(old)
        if old["key"] in editions:
            raise ValueError("Duplicate news edition")
        editions[old["key"]] = old
        items.setdefault(old["item"], old)
    pending = []
    for raw, historical in [(r, False) for r in live] + [(r, True) for r in history]:
        try:
            row = _record(raw, historical, received)
        except (ValueError, KeyError, TypeError, AttributeError, OverflowError):
            # Skip invalid receipts without disclosing any text in runner logs.
            continue
        if row["key"] in editions:
            continue
        if row["item"] in items and row["revision"] <= items[row["item"]]["revision"]:
            # An undated changed body cannot be treated as available at first publication.
            row["revision"] = row["received"]
        editions[row["key"]] = row
        items[row["item"]] = row
        pending.append(row)
    ready = _stamp(max(received, datetime.now(UTC)))
    for row in pending:
        row["ready"] = ready
        validate(row)
    return sorted(editions.values(), key=lambda r: (r["revision"], r["received"], r["key"]))


def index(news, asof=None):
    """Index by economic object. Revisions that remove a mention retire it."""
    bound = _time(asof) if asof is not None else None
    by_asset = defaultdict(list)
    subjects = defaultdict(set)
    for row in news:
        if bound is None or _time(row["ready"]) <= bound:
            subjects[row["item"]].update(row["scores"])
    for row in news:
        if bound is not None and _time(row["ready"]) > bound:
            continue
        for asset in subjects[row["item"]]:
            by_asset[asset].append((_time(row["revision"]), row))
    result = {}
    for asset, values in by_asset.items():
        values.sort(key=lambda t: (t[0], t[1]["received"], t[1]["key"]))
        result[asset] = ([x[0] for x in values], values)
    return result


def selected(ix, asset, cutoff, live=False):
    """Identical six-hour membership for rule and per-company semantic arms."""
    cut = _time(cutoff)
    times, items = ix.get(asset, ([], []))
    visible = {}
    for t, row in items[bisect_right(times, cut-6*HOUR):bisect_right(times, cut)]:
        if live and (row["history"] or _time(row["ready"]) > cut or _time(row["received"]) > cut):
            continue
        visible[row["item"]] = (t, row)
    seen_title, seen_body = set(), set()
    for t, row in sorted(visible.values(), key=lambda p: (p[0], p[1]["key"])):
        if asset not in row["scores"] or row["headline"] in seen_title or row["body"] in seen_body:
            continue
        seen_title.add(row["headline"])
        seen_body.add(row["body"])
        yield t,row


def features(ix, asset, cutoff, live=False):
    """Historical publication clock, live receipt clock, one-hour half-life."""
    cut = _time(cutoff)
    out = dict(n=0, heat=0., net=0., neutral=0., sina=0., bbc=0.,
               supply=0., demand=0., inventory=0., risk=0.)
    for t, row in selected(ix,asset,cut,live):
        relevance, direction, *channels = row["scores"][asset]
        weight = relevance * (2 ** (-((cut-t) / HOUR)))
        out["n"] += 1
        out[row["source"]] += 1.
        out["heat"] += weight
        out["net"] += weight * direction
        if not direction:
            out["neutral"] += weight
        for name, sign in zip(("supply", "demand", "inventory", "risk"), channels):
            out[name] += weight * sign
    return out
