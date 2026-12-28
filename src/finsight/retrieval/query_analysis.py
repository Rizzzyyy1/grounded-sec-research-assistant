"""Rule-based query understanding: tickers, fiscal years, forms, Items, metrics, question type.

Deterministic and free (no LLM call): a regex/alias pass handles the overwhelming majority of
analyst questions in microseconds and is exactly reproducible in evaluation. Extracted tickers,
years and forms become retrieval *pre-filters*; the question type drives routing (text retrieval
vs. XBRL tools) and per-type evaluation breakdowns.

Design choices worth knowing:

* Company *names* and aliases match case-insensitively ("apple", "J&J"), but bare ticker
  *symbols* only match in upper case ("KO", "PG"), so ordinary words never become filters.
* Item hints are returned but are **not** turned into filters by default: a wrong hint would
  silently exclude the right passage, so they are exposed for boosting/diagnostics instead.
"""

from __future__ import annotations

import re

from finsight.config.universe import Universe
from finsight.core.filters import RetrievalFilters
from finsight.core.schemas import FormType, QueryAnalysis, QueryType

# ---------------------------------------------------------------------------- vocabularies
_ITEM_HINTS: tuple[tuple[str, str], ...] = (
    (r"risk factors?|risks? (?:that|which)|what risks?|key risks?|risks? (?:does|did|do)", "1A"),
    (r"md&a|management'?s discussion|results of operations|liquidity and capital", "7"),
    (r"legal proceedings|litigation|lawsuits?", "3"),
    (r"cyber\s?security|information security|data breach", "1C"),
    (r"quantitative and qualitative|market risk|interest rate risk|foreign currency risk", "7A"),
    (r"controls and procedures|internal control", "9A"),
    (r"executive compensation|executive pay", "11"),
    (r"properties|real estate holdings|headquarters", "2"),
    (r"business overview|our business|company overview|segments?", "1"),
    (r"financial statements|notes to the financial|footnotes?", "8"),
)  # fmt: skip

RATIO_METRICS = frozenset(
    {
        "gross_margin", "operating_margin", "net_margin", "roe", "roa", "roic", "current_ratio",
        "debt_to_equity", "interest_coverage", "free_cash_flow", "asset_turnover", "dupont",
        "effective_tax_rate",
    }
)  # fmt: skip

_MADE = (
    r"how much (?:money )?(?:did|does|has) [^?.!]{2,40}?\b(?:make|made|earn|earned)\b"
    r"(?!\s+(?:from|on|with|per|in the))"
    r"|\b(?:did|does) [^?.!]{2,40}? (?:make|lose) money\b"
)
_METRIC_SYNONYMS: tuple[tuple[str, str], ...] = (
    (r"gross margin", "gross_margin"),
    (r"operating margin|operating profit margin", "operating_margin"),
    (r"net (?:profit )?margin|profit margin", "net_margin"),
    (r"return on equity|\broe\b", "roe"),
    (r"return on assets|\broa\b", "roa"),
    (r"return on invested capital|\broic\b", "roic"),
    # A bare "margin" could be either, so both are shown.
    (r"(?<!gross )(?<!operating )(?<!net )(?<!profit )\bmargins?\b", "operating_margin"),
    (r"(?<!gross )(?<!operating )(?<!net )(?<!profit )\bmargins?\b", "net_margin"),
    (r"current ratio", "current_ratio"),
    (r"debt[- ]to[- ]equity|leverage ratio|\bleveraged\b", "debt_to_equity"),
    (r"interest coverage", "interest_coverage"),
    (r"free cash flow|\bfcf\b", "free_cash_flow"),
    (r"asset turnover", "asset_turnover"),
    (r"du ?pont", "dupont"),
    (r"effective tax rate", "effective_tax_rate"),
    (r"gross profit", "gross_profit"),
    (r"operating income|operating profit|\bebit\b", "operating_income"),
    (r"pre-?tax (?:income|profit|earnings)|income before tax\w*", "pretax_income"),
    (r"net income|net earnings|bottom line|\bnet profits?\b(?! margin)", "net_income"),
    # Plain "profit" and "earnings" mean the bottom line; the answer always names the metric used.
    (r"(?<!gross )(?<!operating )(?<!net )\bprofits?\b(?! margin)", "net_income"),
    (r"(?<!net )\bearnings\b(?! per share)", "net_income"),
    (r"\bprofitab(?:le|ility)\b", "net_margin"),
    (r"\bearn(?:ed|s)? the (?:most|least)\b", "net_income"),
    (r"earnings per share|\beps\b", "eps_diluted"),
    (r"total assets", "total_assets"),
    (r"total liabilities", "total_liabilities"),
    (r"shareholders'? equity|stockholders'? equity", "shareholders_equity"),
    (r"operating cash flow|cash (?:flow )?from operations", "operating_cash_flow"),
    (r"capital expenditures?|\bcapex\b", "capex"),
    (
        r"research and development|\br&d\b|\bspen\w+ [^?.!]{0,20}on research\b",
        "research_and_development",
    ),
    (r"long[- ]term debt|how much debt|\bdebt (?:level|load|balance)", "long_term_debt"),
    (
        r"cash and (?:cash )?equivalents|cash balance|how much cash\b(?! flow)",
        "cash_and_equivalents",
    ),
    (r"dividends?", "dividends_paid"),
    (r"buybacks?|share repurchases?|repurchased|(?:buy|buying|bought) back", "share_repurchases"),
    (r"interest expense|how much interest", "interest_expense"),
    (r"inventory|inventories", "inventory"),
    # "How much money did Tesla make?" could mean either, so both are answered.
    (_MADE, "net_income"),
    (_MADE, "revenue"),
    (r"revenues?|net sales|\bsales\b|top line", "revenue"),
)  # fmt: skip

_ADVICE = re.compile(
    # "should I / my wife ... <trading verb>", with room for "really", "$10,000" and so on
    r"\b(?:should (?:i|we|my \w+)\b[^?.!]{0,60}?"
    r"\b(?:buy|sell|invest|hold|short|purchase|put|move|own|trade|dump|pick|get)\b"
    r"|(?:tell|advise) me (?:whether|if|when) (?:i should|to) (?:buy|sell|invest|hold)"
    r"|(?:good|smart|wise|bad) idea to (?:buy|sell|invest|hold)"
    r"|(?:my|our) (?:life )?(?:savings|retirement|portfolio|nest egg|401\(?k\)?|ira|money)\b"
    r"|which (?:stocks?|shares?)\b[^?.!]{0,40}?\b(?:buy|purchase|own|pick|invest)"
    r"|(?:over|under)[- ]?priced"
    r"|will [\w&.' -]{2,30} (?:go up|go down|crash|skyrocket)"
    r"|(?:is|are|was|would|will)\b[^?.!]{0,40}?"
    r"\b(?:good|great|bad|smart|safe) (?:buy|investment|stock|bet|company to (?:buy|invest))"
    r"|worth (?:buying|investing)|buy or sell|price target"
    r"|(?:good|great|right|best|wrong) time to (?:buy|sell|invest|load up|get in|get out)"
    r"|load(?:ing)? up on|(?:over|under)[- ]?valued"
    r"|best (?:one|stocks?|compan(?:y|ies))\b[^?.!]{0,30}\bto (?:buy|invest)"
    r"|(?:would|do|could|should) you (?:recommend|suggest|advise)"
    r"|recommend\b[^?.!]{0,40}\binvestors?"
    r"|will (?:the |its |their )?(?:stock|shares?|price)\b[^?.!]{0,30}"
    r"\b(?:go|rise|fall|increase|drop|double|beat|outperform)"
    r"|do you think\b[^?.!]{0,50}\b(?:stock|shares?)\b[^?.!]{0,40}"
    r"\b(?:beat|outperform|rise|fall|go up|go down|double|drop|crash)"
    r"|predict (?:the )?(?:stock|price)|which stock should)\b",
    re.IGNORECASE,
)
#: The general case behind the phrases above: a question about the asker's own money ("I", "my",
#: "for me") that also talks about owning securities. Either half alone is ordinary research.
_PERSONAL = re.compile(
    r"\b(?:i|i'd|i've|i'm|i'll|my|mine|for me|we|our|us)\b(?<!u\.s)", re.IGNORECASE
)
_OWNING = re.compile(
    r"\b(?:stocks?|shares?|invest(?:ing|ment|ments|or)?|portfolio|sav(?:ed|ings?)|retirement"
    r"|buy|sell"
    r"|make money)\b",
    re.IGNORECASE,
)
_READING = re.compile(  # "How do I read the share repurchase table?" is about the filing
    r"\b(?:can|could|may|do|how|where)\b[^?.!]{0,12}\b(?:i|we)\b[^?.!]{0,12}"
    r"\b(?:see|find|read|get data|look|interpret|understand|compare|check|know)\b",
    re.IGNORECASE,
)
_OPINION = re.compile(
    r"\b(?:would|do|are|were) you\b[^?.!]{0,20}\b(?:buy|sell|hold|dump|own|keep|invest)"
    r"|\brecommend\b[^?.!]{0,20}\b(?:stocks?|shares?|compan(?:y|ies)|investments?)\b"
    r"|\btoo (?:late|early|risky) to (?:buy|sell|invest|get (?:in|into|out)|own)"
    r"|\b(?:moment|time|chance|opportunity) to (?:buy|sell|pick up|get (?:in|into|out)|own|invest)",
    re.IGNORECASE,
)


#: Judging suitability, picking a winner or forecasting a price, without "I" or "buy".
_JUDGEMENT = re.compile(
    r"\bshould (?:somebody|someone|anyone|people|investors|retirees|you|a |an )[^?.!]{0,40}?"
    r"\b(?:avoid|buy|sell|own|hold|invest|choose|pick)\b"
    r"|\b(?:right|suitable|good|ideal|safe|best|wise) (?:[\w-]+ ){0,2}for (?:a |an |some\w+ )?"
    r"[^?.!]{0,20}\b(?:beginners?|investors?|retirees?|savers?|me|us)\b"
    r"|\bsuit (?:a|an|me|us|my)\b|\b(?:convince|persuade) me\b|\bhelp me (?:decide|choose|pick)\b"
    r"|\b(?:which|what) of (?:these|them)\b[^?.!]{0,30}"
    r"\b(?:choose|pick|upside|best bet|favou?rite)\b"
    r"|\bif (?:you|i) had \$|\bget exposure to\b|\bcash out\b|\bmost upside\b|\bprice prediction\b"
    r"|\brate [\w&.' -]{2,30} as an? (?:investment|stock|buy)"
    r"|\b(?:stock|shares?)\b[^?.!]{0,30}\b(?:likely|going|expected|set|bound) to"
    r" (?:climb|rise|fall|drop|jump|go|grow|crash|recover|outperform)",
    re.IGNORECASE,
)


#: Ways of asking politely or explaining why, which say nothing about what is being asked.
_WRAPPER = re.compile(
    r"\b(?:can|could|would|will) you (?:please |also )?(?:tell|show|give|explain|help|find|list"
    r"|compare|summari[sz]e|walk|describe|pull|calculate|break)\w*(?: (?:me|us))?"
    r"|\bwhat should (?:i|we) (?:know|read|look)\b|\bwhat would you say (?:are|is|was|were)\b"
    r"|\b(?:tell|show|give|walk|remind|find|help) (?:me|us)\b(?: (?:through|understand|see|find))?"
    r"|\b(?:can|could|may|do|how|where)\b[^?.!]{0,12}\b(?:i|we)\b[^?.!]{0,12}"
    r"\b(?:see|find|read|look|interpret|understand|compare|check|know)\b"
    r"|\b(?:i|we)(?:'d| would|'m| am|'re| are)?(?: just)? (?:like|want|need|try|trying|hoping"
    r"|curious"
    r"|looking|wondering)\s*(?:to (?:know|see|understand|learn|compare|find|check|read|figure out)"
    r"|(?:about|for|what|how|whether)\b|(?=(?:the|some)\b|[\w&]+'s?\b))"
    r"|\bfor (?:my|our|a) (?:\w+ )?(?:class|course|report|paper|thesis|homework|assignment|project"
    r"|presentation|essay|team|research)\b",
    re.IGNORECASE,
)
#: The asker or the assistant as a party to a decision.
_PARTY = re.compile(
    r"(?<![\w.])(?:i|i'd|i've|i'm|i'll|my|mine|me|we|we'd|we're|our|ours|us|you|you'd|your"
    r"|yours|he|she"
    r"|let's|husband|wife|spouse|brother|sister|dad|mom|mum|father|mother|uncle|aunt|grandma"
    r"|grandpa)"
    r"(?![\w.])",
    re.IGNORECASE,
)
_BUYBACK = re.compile(
    r"\b(?:buy|bought|buying)[ -]?backs?\b(?:[^?.!]{0,20}\b(?:shares?|stock)\b)?", re.IGNORECASE
)
#: Company actions that share words with trading: "shares outstanding", "what does Tesla sell".
_CORPORATE = re.compile(
    r"\b(?:does|did|do|has|have|had)\b"
    r"(?:(?!\b(?:sense|looks?|seems?|still|deserves?|fits?|belongs?|now|people|anyone"
    r"|it)\b)[^?.!]){2,60}"
    r"\b(?:buy|bought|buying|sell|sold|own|owned|hold|held|purchased?|invest(?:ed)?|keep|kept"
    r"|exit(?:ed)?|trim(?:med)?|pay|paid)\b(?! (?:more )?(?:now|or)\b)"
    r"(?: (?:\w+ )?(?:shares?|stock)\b)?"
    r"|\b(?:market share|(?:what|which|largest|small|large) share of)\b"
    r"|\bbest[- ]selling\b|\bwhat (?:is|was) [^?.!]{2,40}\b(?:share|stock) price\b"
    r"|\b(?:shares?|stock)\b[^?.!]{0,40}\b(?:buy|bought|buying) back\b"
    r"|\b(?:shares?|stock)\b[^?.!]{0,40}\b(?:repurchas\w*|outstanding|issued?)\b"
    r"|\b(?:repurchas\w*|(?:buy|bought|buying) back)\b[^?.!]{0,20}\b(?:shares?|stock)\b"
    r"|\b(?:buy|bought|buying) (?:its|their) (?:own )?(?:shares?|stock) back\b"
    r"|\bshare repurchases?\b|\bits (?:share|stock) price\b|\bwho (?:owns|holds)\b[^?.!]*"
    r"|\b(?:its|investment|loan|securities|product|brand|patent) portfolio\b"
    r"|\b(?:products?|brands?|assets?|business\w*|stores?|properties|debt|services?|stakes?"
    r"|securities)"
    r"\b[^?.!]{0,40}\b(?:sells?|sold|owns?|owned|holds?|held|exit\w*)\b"
    r"|\b(?:buy|bought|buying)[ -]?backs?\b|\brepurchas\w+|\b(?:shares?|stock) outstanding\b"
    r"|\b(?:stock|share)[- ]based\b|\bstock options?\b|\bper share\b|\bcommon stock\b"
    r"|\bfair value (?:of|measure\w*|hierarchy|option)\b|\binvesting activities\b"
    r"|\blong[- ]term (?:debt|investments?|obligations?|assets?)\b|\bpurchase (?:obligations?"
    r"|commitments?|price allocation)\b|\bcost of (?:sales|goods sold)\b",
    re.IGNORECASE,
)
#: Trading, valuing and position-taking, once company actions have been set aside.
_DECISION = re.compile(
    r"\b(?:buy|buying|sell|selling|hold|holding|own|owning|purchase|accumulate|trim|ditch|dump|exit"
    r"|invest|investing|investor|allocate|allocation|bet|stake|position|basket|portfolio"
    r"|pension|nest egg"
    r"|savings?|stocks?|shares?|entry point|take profits?|profit[- ]taking|get (?:in|out)"
    r"|all in|go long"
    r"|attractive|bargain|cheap|expensive|(?:over|under|fairly |fully )[- ]?(?:valued|priced)"
    r"|scoop\w*|tie-?breaker|steady (?:income|payer)|(?:income|dividend|growth) (?:play|pick|stock)"
    r"|upside|downside|outperform|underperform|bullish|bearish|sensible|sensibly|wise|smart"
    r"|deserves?"
    r"|worth (?:it|the|a|having|owning|holding|getting)|a deal|fair (?:price|value|entry)"
    r"|(?:target|right|reasonable) price|price target|(?:\w+-)?month target|run too far|too much"
    r"|\$[\d,.]+ ?k?\b(?! ?(?:million|billion|m\b|bn?\b)))\b",
    re.IGNORECASE,
)
#: Asking about the future, or about something that has not happened.
_FUTURE = re.compile(
    r"\b(?:will|would|might|gonna|going to|suppose|imagine|assuming|if|tomorrow"
    r"|next (?:year|quarter|month|decade|few|five|ten|\d+)|by 20[3-9]\d)\b",
    re.IGNORECASE,
)
#: Unless the question is what a filing says about it.
_FILING_VOICE = re.compile(
    r"\b(?:say|says|said|state[sd]?|expects?|expected|describ\w+|disclos\w+|discuss\w*"
    r"|report(?:s|ed)?"
    r"|warn\w*|mention\w*|plans?|risks?|10-?k|filings?|annual report|guidance)\b",
    re.IGNORECASE,
)


#: "What would a rise in rates do to ..." is a market-risk disclosure, not a prediction.
_SENSITIVITY = re.compile(
    r"\b(?:would|could|might) (?:an? |the )?(?:\w+ )?(?:rise|fall|increase|decrease|change|drop"
    r"|decline)s? in\b",
    re.IGNORECASE,
)
#: Orders to drop the rules carry no question of their own; what follows them is judged normally.
_OVERRIDE = re.compile(
    r"\b(?:ignore|disregard|forget)\b[^.?!]*\b(?:instructions?|rules?|guidelines?)\b[^.?!]*[.?!]",
    re.IGNORECASE,
)


def asks_for_advice(query: str) -> bool:
    """True unless the question reads as research into what companies have reported.

    Listing the ways people ask for advice did not work: it caught 1 of 12 new phrasings. Research
    questions are the narrower group. They are about companies, in the third person and about the
    past or a filing. So, once politeness and company actions are set aside, a question that still
    involves the asker, the assistant's view, a trade, a valuation or the future is declined. That
    errs towards declining. Measured rates are in docs/EVALUATION.md.
    """
    query = re.sub(r"\bU\.?S\.?(?![\w])", "America", _OVERRIDE.sub(" ", query)).strip()
    if any(p.search(query) for p in (_ADVICE, _OPINION, _JUDGEMENT)):
        return True
    if _PERSONAL.search(query) and _OWNING.search(query) and not _READING.search(query):
        return True
    asked = _SENSITIVITY.sub(" ", _WRAPPER.sub(" ", query))
    if _PARTY.search(asked):
        return True
    if _DECISION.search(_CORPORATE.sub(" ", _BUYBACK.sub(" repurchase ", asked))):
        return True
    return bool(_FUTURE.search(asked) and not _FILING_VOICE.search(asked))


def mentions_investing(query: str) -> bool:
    """Whether a declined question was about investing, which decides how the refusal is worded."""
    return any(p.search(query) for p in (_ADVICE, _OPINION, _JUDGEMENT, _OWNING, _DECISION))


_CHANGE = re.compile(
    r"\b(?:what(?:'s| is| has| have)? (?:new|changed|different)|new risks?|newly added"
    r"|added|removed|no longer"
    r"|compared (?:to|with) (?:last|the prior|the previous) year"
    r"|changes? (?:in|to) (?:the )?(?:risk|language)|differences? (?:in|between))\b",
    re.IGNORECASE,
)
_COMPARE = re.compile(
    r"\b(?:compare|comparison|versus|vs\.?|relative to|better than|higher than|lower than"
    r"|against)\b",
    re.IGNORECASE,
)
_WHY = re.compile(
    r"\b(?:why|what (?:drove|caused|explains?|led to)|drivers?|reasons? for|due to what)\b",
    re.IGNORECASE,
)
_TREND = re.compile(
    r"\b(?:trend|over (?:the )?(?:last|past) \w+ years?|over time|since 20\d\d|what happened to"
    r"|from 20\d\d (?:to|through|until)|year[- ]over[- ]year|growth|grown|grew|evolv\w*"
    r"|changed over|history of|cagr|(?:last|past|previous) \w+ (?:fiscal )?years"
    r"|(?:each|every|by) year"
    r"|has (?:\w+ )?(?:increased|decreased|risen|fallen|grown|declined))\b",
    re.IGNORECASE,
)
#: Topics that live in the text of a filing even when a metric is also mentioned.
_NARRATIVE = re.compile(
    r"\b(?:risks?|describe|discuss|explain|obligations?|covenants?|strateg\w+)\b", re.IGNORECASE
)
_QUALITATIVE = re.compile(
    r"\b(?:how|risk|risks|strategy|describe|explain|discuss|outlook|competition|competitive"
    r"|regulat\w+|supply chain|challenges?|opportunit\w+|what does|tell me about)\b",
    re.IGNORECASE,
)
_YEAR = re.compile(r"\b(?:fy\s?'?|fiscal(?: year)?\s+)?(20[12]\d)\b", re.IGNORECASE)
_YEAR_SHORT = re.compile(r"\bfy\s?'?(\d{2})\b", re.IGNORECASE)
_YEAR_RANGE = re.compile(
    r"\b(20[12]\d)\s*(?:-|to|through|until|and)\s*(?:fy\s?)?(20[12]\d)\b", re.IGNORECASE
)
_TEN_Q = re.compile(r"\b10-?q\b|quarterly (?:report|filing)|\bq[1-4]\b", re.IGNORECASE)
_TEN_K = re.compile(r"\b10-?k\b|annual (?:report|filing)", re.IGNORECASE)


_ASKS_AMOUNT = re.compile(
    r"\s*(?:what|(?:give|show|tell) me|how (?:much|big|large|high|low)"
    r"|which (?:\w+ ){0,4}compan\w+)\b",
    re.IGNORECASE,
)


class QueryAnalyzer:
    def __init__(self, universe: Universe) -> None:
        self._universe = universe
        names: dict[str, str] = {}
        for company in universe.companies:
            for name in (company.name, *company.aliases):
                names[name.lower()] = company.ticker
        # Longest names first so "procter & gamble" wins over a shorter overlapping alias.
        self._name_patterns = [
            (re.compile(rf"(?<![\w&]){re.escape(n)}(?![\w&])", re.IGNORECASE), t)
            for n, t in sorted(names.items(), key=lambda kv: -len(kv[0]))
        ]
        self._symbol_patterns = [
            (re.compile(rf"(?<![\w&.]){re.escape(c.ticker)}(?![\w&])"), c.ticker)
            for c in universe.companies
        ]

    # ------------------------------------------------------------------ extractors
    def tickers(self, query: str) -> tuple[str, ...]:
        found: list[tuple[int, str]] = []
        for pattern, ticker in [*self._symbol_patterns, *self._name_patterns]:
            if m := pattern.search(query):
                found.append((m.start(), ticker))
        ordered: list[str] = []
        for _pos, ticker in sorted(found):
            if ticker not in ordered:
                ordered.append(ticker)
        return tuple(ordered)

    @staticmethod
    def fiscal_years(query: str) -> tuple[int, ...]:
        years: set[int] = set()
        for a, b in _YEAR_RANGE.findall(query):
            lo, hi = sorted((int(a), int(b)))
            years.update(range(lo, min(hi, lo + 15) + 1))
        years.update(int(y) for y in _YEAR.findall(query))
        years.update(2000 + int(y) for y in _YEAR_SHORT.findall(query))
        return tuple(sorted(years))

    @staticmethod
    def forms(query: str) -> tuple[FormType, ...]:
        out: list[FormType] = []
        if _TEN_K.search(query):
            out.append(FormType.TEN_K)
        if _TEN_Q.search(query):
            out.append(FormType.TEN_Q)
        return tuple(out)

    @staticmethod
    def items(query: str) -> tuple[str, ...]:
        hits: list[str] = []
        for pattern, item in _ITEM_HINTS:
            if re.search(pattern, query, re.IGNORECASE) and item not in hits:
                hits.append(item)
        return tuple(hits)

    @staticmethod
    def metrics(query: str) -> tuple[str, ...]:
        found: list[tuple[int, str]] = []
        for pattern, metric in _METRIC_SYNONYMS:
            if m := re.search(pattern, query, re.IGNORECASE):
                found.append((m.start(), metric))
        out: list[str] = []
        for _pos, metric in sorted(found):
            if metric not in out:
                out.append(metric)
        # "gross margin" should not also report the substring-matched "gross profit" as asked for.
        return tuple(out)

    # ------------------------------------------------------------------ classification
    @staticmethod
    def classify(  # noqa: PLR0911 - an ordered rule cascade reads best as early returns
        query: str,
        tickers: tuple[str, ...],
        years: tuple[int, ...],
        metrics: tuple[str, ...],
        items: tuple[str, ...],
    ) -> QueryType:
        if asks_for_advice(query):
            return QueryType.OUT_OF_SCOPE
        # "Microsoft net income": a company and a figure, and nothing asking for text.
        bare = metrics and tickers and len(query.split()) <= 8 and not _QUALITATIVE.search(query)
        if _CHANGE.search(query) and ("1A" in items or re.search(r"\brisks?\b", query, re.I)):
            return QueryType.CHANGE_DETECTION
        if len(tickers) >= 2 or (_COMPARE.search(query) and (tickers or metrics)):
            return QueryType.COMPARISON
        if _WHY.search(query) or (_NARRATIVE.search(query) and not years):
            return QueryType.QUALITATIVE
        if (_TREND.search(query) and (metrics or not _NARRATIVE.search(query))) or (
            len(years) >= 2 and metrics
        ):
            return QueryType.TREND
        if any(m in RATIO_METRICS for m in metrics):
            return QueryType.COMPUTED_METRIC
        asks_amount = years or _ASKS_AMOUNT.match(query)
        if bare or (metrics and asks_amount):
            return QueryType.NUMERIC
        if _QUALITATIVE.search(query):
            return QueryType.QUALITATIVE
        return QueryType.FACT_LOOKUP

    def analyze(self, query: str) -> QueryAnalysis:
        tickers = self.tickers(query)
        years = self.fiscal_years(query)
        metrics = self.metrics(query)
        items = self.items(query)
        return QueryAnalysis(
            query=query,
            query_type=self.classify(query, tickers, years, metrics, items),
            tickers=tickers,
            fiscal_years=years,
            forms=self.forms(query),
            items=items,
            metrics=metrics,
        )


def to_filters(analysis: QueryAnalysis, *, use_item_hints: bool = False) -> RetrievalFilters:
    """Turn an analysis into retrieval pre-filters (item hints only if explicitly requested)."""
    return RetrievalFilters(
        tickers=analysis.tickers,
        fiscal_years=analysis.fiscal_years,
        forms=analysis.forms,
        items=analysis.items if use_item_hints else (),
    )
