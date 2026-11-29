"""기존 로테이션 종목 목록의 시세 전용 스냅샷."""

KR_UNIVERSE = [
    # 기존 20종목 (반도체/2차전지 포함)
    ("005930", "삼성전자"), ("000660", "SK하이닉스"), ("035420", "NAVER"), ("035720", "카카오"),
    ("005380", "현대차"), ("000270", "기아"), ("051910", "LG화학"), ("006400", "삼성SDI"),
    ("105560", "KB금융"), ("055550", "신한지주"), ("012330", "현대모비스"), ("373220", "LG에너지솔루션"),
    ("068270", "셀트리온"), ("003670", "포스코퓨처엠"), ("005490", "POSCO홀딩스"), ("015760", "한국전력"),
    ("032830", "삼성생명"), ("086790", "하나금융지주"), ("316140", "우리금융지주"), ("034730", "SK"),
    # 섹터 분산 추가 25종목 — 통신/에너지/해운/화학/비철금속/은행/보험/IT서비스/상사/화장품/
    # 식품/건설/방산/게임/엔터/핀테크/바이오/전자부품/소재/증권
    ("017670", "SK텔레콤"), ("030200", "KT"), ("096770", "SK이노베이션"), ("010950", "S-Oil"),
    ("011200", "HMM"), ("011170", "롯데케미칼"), ("010130", "고려아연"), ("024110", "기업은행"),
    ("000810", "삼성화재"), ("018260", "삼성에스디에스"), ("028260", "삼성물산"), ("090430", "아모레퍼시픽"),
    ("097950", "CJ제일제당"), ("051900", "LG생활건강"), ("000720", "현대건설"), ("047810", "한국항공우주"),
    ("259960", "크래프톤"), ("036570", "엔씨소프트"), ("352820", "하이브"), ("323410", "카카오뱅크"),
    ("207940", "삼성바이오로직스"), ("009150", "삼성전기"), ("011790", "SKC"), ("006800", "미래에셋증권"),
    ("005940", "NH투자증권"),
    # 소형주 프로브(app/kr_smallcap_probe.py)에서 ema_cross 게이트 통과 + 실제 매수&보유 우상향 확인된 종목
    ("058470", "리노공업"), ("214150", "클래시스"), ("041830", "인바디"),
    # 2차 확장 프로브(app/kr_candidate_probe2.py, app/kr_lowprice_probe3.py) 통과분 —
    # 게이트 통과했어도 매수&보유가 실제로 하락한 종목(덴티움/대상/한국가스공사/흥국화재/팬오션 등)은 제외
    ("214450", "파마리서치"), ("161890", "한국콜마"), ("003690", "코리안리"), ("001270", "부국증권"),
    ("003540", "대신증권"), ("082640", "동양생명"), ("003230", "삼양식품"), ("001510", "SK증권"),
    ("005180", "빙그레"), ("029780", "삼성카드"),
    # 3차 확장(app/kr_top200_probe.py, 코스피 시총상위 200 스크리닝) — PF 5 이상 최상위권만 채택
    ("042700", "한미반도체"), ("402340", "SK스퀘어"), ("022100", "포스코DX"), ("007660", "이수페타시스"),
    ("307950", "현대오토에버"), ("298040", "효성중공업"),
]

US_UNIVERSE = [
    ("AAPL", "NAS", "Apple"), ("MSFT", "NAS", "Microsoft"), ("GOOGL", "NAS", "Alphabet"),
    ("AMZN", "NAS", "Amazon"), ("NVDA", "NAS", "Nvidia"), ("META", "NAS", "Meta"),
    ("TSLA", "NAS", "Tesla"), ("ADBE", "NAS", "Adobe"), ("NFLX", "NAS", "Netflix"),
    ("INTC", "NAS", "Intel"), ("AMD", "NAS", "AMD"), ("QCOM", "NAS", "Qualcomm"),
    ("COST", "NAS", "Costco"), ("PEP", "NAS", "PepsiCo"), ("CSCO", "NAS", "Cisco"),
    ("JPM", "NYS", "JPMorgan"), ("V", "NYS", "Visa"), ("JNJ", "NYS", "J&J"),
    ("WMT", "NYS", "Walmart"), ("PG", "NYS", "P&G"), ("UNH", "NYS", "UnitedHealth"),
    ("HD", "NYS", "Home Depot"), ("MA", "NYS", "Mastercard"), ("XOM", "NYS", "ExxonMobil"),
    ("KO", "NYS", "Coca-Cola"), ("DIS", "NYS", "Disney"),
    # 소형주 프로브(app/us_smallcap_probe.py)에서 ema_cross 게이트 통과 + 실제 매수&보유 우상향 확인된 종목
    ("GRC", "NYS", "Gorman-Rupp"), ("AAON", "NAS", "AAON"),
    # 2차 확장 프로브(app/us_candidate_probe2.py, app/us_lowprice_probe3.py) 통과분 —
    # 게이트 통과했어도 매수&보유가 실제로 하락한 종목(IDEXX Labs/American Airlines 등)은 제외
    ("T", "NYS", "AT&T"), ("FIX", "NYS", "Comfort Systems"), ("SAIA", "NAS", "Saia"),
    ("BAC", "NYS", "Bank of America"), ("CASY", "NAS", "Casey's General"), ("KMI", "NYS", "Kinder Morgan"),
    ("GOLD", "NYS", "Barrick"), ("KEY", "NYS", "KeyCorp"), ("RF", "NYS", "Regions Financial"),
    ("HBAN", "NAS", "Huntington Bancshares"),
    # 3차 확장(app/us_top500_probe.py, S&P500 스크리닝) — PF 5 이상 최상위권만 채택
    ("CIEN", "NYS", "Ciena"), ("CVNA", "NYS", "Carvana"), ("FICO", "NYS", "Fair Isaac"),
    ("RCL", "NYS", "Royal Caribbean Group"), ("BKNG", "NAS", "Booking Holdings"), ("HOOD", "NAS", "Robinhood Markets"),
    ("GE", "NYS", "GE Aerospace"), ("LRCX", "NAS", "Lam Research"), ("NUE", "NYS", "Nucor"),
    ("NTRS", "NAS", "Northern Trust"), ("GLW", "NYS", "Corning Inc."), ("DELL", "NYS", "Dell Technologies"),
    ("IBM", "NYS", "IBM"), ("APO", "NYS", "Apollo Global Management"), ("AMAT", "NAS", "Applied Materials"),
    ("IBKR", "NAS", "Interactive Brokers"), ("KKR", "NYS", "KKR & Co."),
]
