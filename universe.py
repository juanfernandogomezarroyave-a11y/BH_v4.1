"""
universe.py — Universos de Bargain Hunter v4.0

Universos disponibles (orden por alpha esperado en momentum):
  russell2000     → 2000 small caps — MEJOR para momentum (IC más alto)
  midcap400       → S&P MidCap 400 — sweet spot momentum + quality
  smallcap600     → S&P SmallCap 600 — más calidad que Russell 2000
  russell1000     → ~1000 large+mid caps — quality factor fuerte
  sector_momentum → holdings de sectores con mejor momentum relativo
  nasdaq100       → 100 tech/growth — horizonte más corto ideal
  growth          → universo growth amplio (~200 tickers)
  value           → universo value clásico (~200 tickers)
  sp100           → solo para pruebas rápidas
  sp500           → referencia — menor alpha de momentum esperado
  custom          → lista propia en config.py

Cada universo retorna una lista de dicts:
  [{"ticker": "AAPL", "name": "Apple Inc.", "sector": "Technology"}, ...]
"""

import pandas as pd
import requests
import time
import warnings
warnings.filterwarnings("ignore")

from config import CONFIG


# ─────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────

def _make_stock(ticker, name="", sector=""):
    return {"ticker": ticker.strip().upper(), "name": name, "sector": sector}


def _tickers_only(stocks):
    return [s["ticker"] for s in stocks]


# ─────────────────────────────────────────────────────────
# FUENTES DE DATOS
# ─────────────────────────────────────────────────────────

def _fetch_sp500_github() -> list:
    """S&P 500 desde GitHub (datasets project) — alternativa a Wikipedia."""
    try:
        url = "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
        df  = pd.read_csv(url)
        return [
            _make_stock(row["Symbol"].replace(".", "-"), row.get("Name", ""), row.get("Sector", ""))
            for _, row in df.iterrows()
        ]
    except Exception:
        return []


def _fetch_sp500_wikipedia() -> list:
    """S&P 500 desde Wikipedia."""
    try:
        tables = pd.read_html("https://en.wikipedia.org/wiki/List_of_S%26P_500_companies")
        df     = tables[0]
        return [
            _make_stock(row["Symbol"].replace(".", "-"), row.get("Security", ""), row.get("GICS Sector", ""))
            for _, row in df.iterrows()
        ]
    except Exception:
        return []


def _fetch_sp400_wikipedia() -> list:
    """S&P MidCap 400 desde Wikipedia."""
    try:
        tables = pd.read_html("https://en.wikipedia.org/wiki/List_of_S%26P_400_companies")
        df     = tables[0]
        col_sym  = [c for c in df.columns if "tick" in c.lower() or "symbol" in c.lower()]
        col_name = [c for c in df.columns if "name" in c.lower() or "company" in c.lower() or "security" in c.lower()]
        col_sec  = [c for c in df.columns if "sector" in c.lower() or "gics" in c.lower()]
        if not col_sym:
            return []
        return [
            _make_stock(
                str(row[col_sym[0]]).replace(".", "-"),
                str(row[col_name[0]]) if col_name else "",
                str(row[col_sec[0]])  if col_sec  else ""
            )
            for _, row in df.iterrows()
        ]
    except Exception:
        return []


def _fetch_sp600_wikipedia() -> list:
    """S&P SmallCap 600 desde Wikipedia."""
    try:
        tables = pd.read_html("https://en.wikipedia.org/wiki/List_of_S%26P_600_companies")
        df     = tables[0]
        col_sym  = [c for c in df.columns if "tick" in c.lower() or "symbol" in c.lower()]
        col_name = [c for c in df.columns if "name" in c.lower() or "company" in c.lower() or "security" in c.lower()]
        col_sec  = [c for c in df.columns if "sector" in c.lower() or "gics" in c.lower()]
        if not col_sym:
            return []
        return [
            _make_stock(
                str(row[col_sym[0]]).replace(".", "-"),
                str(row[col_name[0]]) if col_name else "",
                str(row[col_sec[0]])  if col_sec  else ""
            )
            for _, row in df.iterrows()
        ]
    except Exception:
        return []


def _fetch_ishares_etf(url: str, etf_name: str) -> list:
    """Descarga holdings de cualquier ETF de iShares y retorna lista de stocks."""
    try:
        df = pd.read_csv(url, skiprows=9)
        df.columns = [c.strip() for c in df.columns]
        results = []
        for _, row in df.iterrows():
            ticker = str(row.get("Ticker", "")).strip()
            if not ticker or ticker == "-" or not ticker.replace("-", "").isalpha():
                continue
            name   = str(row.get("Name", "")).strip()
            sector = str(row.get("Sector", "")).strip()
            results.append(_make_stock(ticker.replace(".", "-"), name, sector))
        return results
    except Exception:
        return []


def _fetch_russell2000_ishares() -> list:
    """Russell 2000 completo desde el ETF IWM de iShares (~1900 tickers)."""
    return _fetch_ishares_etf(
        "https://www.ishares.com/us/products/239710/ishares-russell-2000-etf"
        "/1467271812596.ajax?fileType=csv&fileName=IWM_holdings&dataType=fund",
        "IWM"
    )


def _fetch_sp400_ishares() -> list:
    """S&P MidCap 400 desde el ETF IJH de iShares (~400 tickers)."""
    return _fetch_ishares_etf(
        "https://www.ishares.com/us/products/239763/ishares-sp-midcap-400-etf"
        "/1467271812596.ajax?fileType=csv&fileName=IJH_holdings&dataType=fund",
        "IJH"
    )


def _fetch_sp600_ishares() -> list:
    """S&P SmallCap 600 desde el ETF IJR de iShares (~600 tickers)."""
    return _fetch_ishares_etf(
        "https://www.ishares.com/us/products/239774/ishares-core-sp-small-cap-etf"
        "/1467271812596.ajax?fileType=csv&fileName=IJR_holdings&dataType=fund",
        "IJR"
    )


# ─────────────────────────────────────────────────────────
# UNIVERSOS ESTÁTICOS (fallbacks)
# ─────────────────────────────────────────────────────────

SP100_STATIC = [
    ("AAPL","Apple Inc.","Technology"),("MSFT","Microsoft Corp.","Technology"),
    ("AMZN","Amazon.com Inc.","Consumer Discretionary"),("NVDA","NVIDIA Corp.","Technology"),
    ("GOOGL","Alphabet Inc.","Technology"),("META","Meta Platforms","Technology"),
    ("BRK-B","Berkshire Hathaway","Financials"),("TSLA","Tesla Inc.","Consumer Discretionary"),
    ("UNH","UnitedHealth Group","Healthcare"),("LLY","Eli Lilly","Healthcare"),
    ("JPM","JPMorgan Chase","Financials"),("V","Visa Inc.","Financials"),
    ("XOM","Exxon Mobil","Energy"),("AVGO","Broadcom Inc.","Technology"),
    ("PG","Procter & Gamble","Consumer Staples"),("MA","Mastercard Inc.","Financials"),
    ("HD","Home Depot","Consumer Discretionary"),("COST","Costco Wholesale","Consumer Staples"),
    ("MRK","Merck & Co.","Healthcare"),("CVX","Chevron Corp.","Energy"),
    ("ABBV","AbbVie Inc.","Healthcare"),("WMT","Walmart Inc.","Consumer Staples"),
    ("PEP","PepsiCo Inc.","Consumer Staples"),("KO","Coca-Cola Co.","Consumer Staples"),
    ("ADBE","Adobe Inc.","Technology"),("CRM","Salesforce Inc.","Technology"),
    ("ACN","Accenture PLC","Technology"),("MCD","McDonald's Corp.","Consumer Discretionary"),
    ("BAC","Bank of America","Financials"),("TMO","Thermo Fisher Scientific","Healthcare"),
    ("CSCO","Cisco Systems","Technology"),("ABT","Abbott Laboratories","Healthcare"),
    ("DHR","Danaher Corp.","Healthcare"),("NFLX","Netflix Inc.","Communication Services"),
    ("TXN","Texas Instruments","Technology"),("LIN","Linde PLC","Materials"),
    ("NEE","NextEra Energy","Utilities"),("WFC","Wells Fargo","Financials"),
    ("AMGN","Amgen Inc.","Healthcare"),("PM","Philip Morris","Consumer Staples"),
    ("RTX","RTX Corp.","Industrials"),("ORCL","Oracle Corp.","Technology"),
    ("IBM","IBM Corp.","Technology"),("INTU","Intuit Inc.","Technology"),
    ("QCOM","Qualcomm Inc.","Technology"),("CAT","Caterpillar Inc.","Industrials"),
    ("SPGI","S&P Global Inc.","Financials"),("GE","GE Aerospace","Industrials"),
    ("HON","Honeywell International","Industrials"),("UPS","United Parcel Service","Industrials"),
    ("ELV","Elevance Health","Healthcare"),("MS","Morgan Stanley","Financials"),
    ("BA","Boeing Co.","Industrials"),("AMAT","Applied Materials","Technology"),
    ("ISRG","Intuitive Surgical","Healthcare"),("MDT","Medtronic PLC","Healthcare"),
    ("SYK","Stryker Corp.","Healthcare"),("GS","Goldman Sachs","Financials"),
    ("BLK","BlackRock Inc.","Financials"),("AXP","American Express","Financials"),
    ("T","AT&T Inc.","Communication Services"),("GILD","Gilead Sciences","Healthcare"),
    ("DE","Deere & Co.","Industrials"),("BKNG","Booking Holdings","Consumer Discretionary"),
    ("CI","Cigna Group","Healthcare"),("REGN","Regeneron Pharma","Healthcare"),
    ("MO","Altria Group","Consumer Staples"),("ADI","Analog Devices","Technology"),
    ("PLD","Prologis Inc.","Real Estate"),("VRTX","Vertex Pharma","Healthcare"),
    ("MDLZ","Mondelez International","Consumer Staples"),("CB","Chubb Ltd.","Financials"),
    ("MMM","3M Co.","Industrials"),("TJX","TJX Companies","Consumer Discretionary"),
    ("SBUX","Starbucks Corp.","Consumer Discretionary"),("C","Citigroup Inc.","Financials"),
    ("DUK","Duke Energy","Utilities"),("SO","Southern Co.","Utilities"),
    ("USB","U.S. Bancorp","Financials"),("AMT","American Tower","Real Estate"),
    ("ZTS","Zoetis Inc.","Healthcare"),("PYPL","PayPal Holdings","Financials"),
    ("NOW","ServiceNow Inc.","Technology"),("SCHW","Charles Schwab","Financials"),
    ("BMY","Bristol-Myers Squibb","Healthcare"),("BSX","Boston Scientific","Healthcare"),
    ("CME","CME Group Inc.","Financials"),("ITW","Illinois Tool Works","Industrials"),
    ("AON","Aon PLC","Financials"),("NSC","Norfolk Southern","Industrials"),
    ("ETN","Eaton Corp.","Industrials"),("APD","Air Products","Materials"),
    ("EOG","EOG Resources","Energy"),("SLB","SLB (Schlumberger)","Energy"),
    ("D","Dominion Energy","Utilities"),("WM","Waste Management","Industrials"),
    ("PNC","PNC Financial","Financials"),("AIG","AIG Inc.","Financials"),
    ("FCX","Freeport-McMoRan","Materials"),("EMR","Emerson Electric","Industrials"),
]

NASDAQ100_STATIC = [
    ("AAPL","Apple Inc.","Technology"),("MSFT","Microsoft Corp.","Technology"),
    ("NVDA","NVIDIA Corp.","Technology"),("AMZN","Amazon.com Inc.","Consumer Discretionary"),
    ("META","Meta Platforms","Technology"),("TSLA","Tesla Inc.","Consumer Discretionary"),
    ("GOOGL","Alphabet Inc. A","Technology"),("AVGO","Broadcom Inc.","Technology"),
    ("COST","Costco Wholesale","Consumer Staples"),("NFLX","Netflix Inc.","Communication Services"),
    ("ASML","ASML Holding","Technology"),("AMD","Advanced Micro Devices","Technology"),
    ("ADBE","Adobe Inc.","Technology"),("QCOM","Qualcomm Inc.","Technology"),
    ("CSCO","Cisco Systems","Technology"),("PEP","PepsiCo Inc.","Consumer Staples"),
    ("INTU","Intuit Inc.","Technology"),("AMAT","Applied Materials","Technology"),
    ("TXN","Texas Instruments","Technology"),("HON","Honeywell International","Industrials"),
    ("AMGN","Amgen Inc.","Healthcare"),("BKNG","Booking Holdings","Consumer Discretionary"),
    ("VRTX","Vertex Pharmaceuticals","Healthcare"),("ISRG","Intuitive Surgical","Healthcare"),
    ("SBUX","Starbucks Corp.","Consumer Discretionary"),("GILD","Gilead Sciences","Healthcare"),
    ("REGN","Regeneron Pharma","Healthcare"),("MU","Micron Technology","Technology"),
    ("ADI","Analog Devices","Technology"),("LRCX","Lam Research","Technology"),
    ("KLAC","KLA Corp.","Technology"),("MDLZ","Mondelez International","Consumer Staples"),
    ("MELI","MercadoLibre Inc.","Consumer Discretionary"),("PANW","Palo Alto Networks","Technology"),
    ("SNPS","Synopsys Inc.","Technology"),("CDNS","Cadence Design Systems","Technology"),
    ("CSX","CSX Corp.","Industrials"),("ADP","Automatic Data Processing","Technology"),
    ("ABNB","Airbnb Inc.","Consumer Discretionary"),("ORLY","O'Reilly Automotive","Consumer Discretionary"),
    ("MAR","Marriott International","Consumer Discretionary"),("FTNT","Fortinet Inc.","Technology"),
    ("MRVL","Marvell Technology","Technology"),("CTAS","Cintas Corp.","Industrials"),
    ("MNST","Monster Beverage","Consumer Staples"),("NXPI","NXP Semiconductors","Technology"),
    ("PAYX","Paychex Inc.","Technology"),("IDXX","IDEXX Laboratories","Healthcare"),
    ("ROST","Ross Stores","Consumer Discretionary"),("PCAR","PACCAR Inc.","Industrials"),
    ("NOW","ServiceNow Inc.","Technology"),("CRWD","CrowdStrike Holdings","Technology"),
    ("DDOG","Datadog Inc.","Technology"),("ZS","Zscaler Inc.","Technology"),
    ("TEAM","Atlassian Corp.","Technology"),("WDAY","Workday Inc.","Technology"),
    ("LULU","Lululemon Athletica","Consumer Discretionary"),("DXCM","DexCom Inc.","Healthcare"),
    ("TTD","Trade Desk Inc.","Technology"),("ON","ON Semiconductor","Technology"),
    ("MCHP","Microchip Technology","Technology"),("FAST","Fastenal Co.","Industrials"),
    ("ODFL","Old Dominion Freight","Industrials"),("CPRT","Copart Inc.","Industrials"),
    ("VRSK","Verisk Analytics","Industrials"),("CEG","Constellation Energy","Utilities"),
    ("KDP","Keurig Dr Pepper","Consumer Staples"),("EXC","Exelon Corp.","Utilities"),
    ("CTSH","Cognizant Technology","Technology"),("GFS","GlobalFoundries","Technology"),
    ("GEHC","GE HealthCare","Healthcare"),("AZN","AstraZeneca","Healthcare"),
    ("PDD","PDD Holdings","Consumer Discretionary"),("TCOM","Trip.com Group","Consumer Discretionary"),
    ("EBAY","eBay Inc.","Consumer Discretionary"),("DLTR","Dollar Tree","Consumer Discretionary"),
    ("BIIB","Biogen Inc.","Healthcare"),("ALGN","Align Technology","Healthcare"),
    ("ANSS","ANSYS Inc.","Technology"),("FANG","Diamondback Energy","Energy"),
    ("OKTA","Okta Inc.","Technology"),("TTWO","Take-Two Interactive","Communication Services"),
    ("ZM","Zoom Video","Technology"),("DOCU","DocuSign Inc.","Technology"),
    ("MRNA","Moderna Inc.","Healthcare"),("ILMN","Illumina Inc.","Healthcare"),
    ("SPLK","Splunk Inc.","Technology"),("ENPH","Enphase Energy","Technology"),
    ("WBD","Warner Bros. Discovery","Communication Services"),("LCID","Lucid Group","Consumer Discretionary"),
    ("RIVN","Rivian Automotive","Consumer Discretionary"),("SGEN","Seagen Inc.","Healthcare"),
    ("MTCH","Match Group","Communication Services"),("BIDU","Baidu Inc.","Technology"),
    ("JD","JD.com Inc.","Consumer Discretionary"),("NTES","NetEase Inc.","Technology"),
    ("SE","Sea Limited","Technology"),("GRAB","Grab Holdings","Technology"),
    ("VRSN","VeriSign Inc.","Technology"),("SWKS","Skyworks Solutions","Technology"),
]

GROWTH_STATIC = [
    ("NVDA","NVIDIA Corp.","Technology"),("META","Meta Platforms","Technology"),
    ("AVGO","Broadcom Inc.","Technology"),("NOW","ServiceNow Inc.","Technology"),
    ("CRWD","CrowdStrike Holdings","Technology"),("PLTR","Palantir Technologies","Technology"),
    ("DDOG","Datadog Inc.","Technology"),("SNOW","Snowflake Inc.","Technology"),
    ("NET","Cloudflare Inc.","Technology"),("ZS","Zscaler Inc.","Technology"),
    ("OKTA","Okta Inc.","Technology"),("MDB","MongoDB Inc.","Technology"),
    ("HUBS","HubSpot Inc.","Technology"),("BILL","Bill Holdings","Technology"),
    ("SHOP","Shopify Inc.","Technology"),("MELI","MercadoLibre Inc.","Consumer Discretionary"),
    ("SE","Sea Limited","Technology"),("APP","AppLovin Corp.","Technology"),
    ("CELH","Celsius Holdings","Consumer Staples"),("CAVA","CAVA Group","Consumer Discretionary"),
    ("BROS","Dutch Bros Inc.","Consumer Discretionary"),("ELF","e.l.f. Beauty","Consumer Staples"),
    ("ONON","On Holding AG","Consumer Discretionary"),("DECK","Deckers Outdoor","Consumer Discretionary"),
    ("LULU","Lululemon Athletica","Consumer Discretionary"),("NKE","Nike Inc.","Consumer Discretionary"),
    ("TSLA","Tesla Inc.","Consumer Discretionary"),("RIVN","Rivian Automotive","Consumer Discretionary"),
    ("NIO","NIO Inc.","Consumer Discretionary"),("LI","Li Auto Inc.","Consumer Discretionary"),
    ("UBER","Uber Technologies","Technology"),("LYFT","Lyft Inc.","Technology"),
    ("DASH","DoorDash Inc.","Technology"),("ABNB","Airbnb Inc.","Consumer Discretionary"),
    ("IONQ","IonQ Inc.","Technology"),("RGTI","Rigetti Computing","Technology"),
    ("SOUN","SoundHound AI","Technology"),("AI","C3.ai Inc.","Technology"),
    ("BBAI","BigBear.ai Holdings","Technology"),("GTLB","GitLab Inc.","Technology"),
    ("CFLT","Confluent Inc.","Technology"),("SMAR","Smartsheet Inc.","Technology"),
    ("AZPN","Aspen Technology","Technology"),("VEEV","Veeva Systems","Healthcare"),
    ("IDXX","IDEXX Laboratories","Healthcare"),("ISRG","Intuitive Surgical","Healthcare"),
    ("EW","Edwards Lifesciences","Healthcare"),("DXCM","DexCom Inc.","Healthcare"),
    ("ENPH","Enphase Energy","Technology"),("FSLR","First Solar Inc.","Technology"),
    ("SEDG","SolarEdge Technologies","Technology"),("RUN","Sunrun Inc.","Technology"),
    ("AFRM","Affirm Holdings","Financials"),("SQ","Block Inc.","Financials"),
    ("PYPL","PayPal Holdings","Financials"),("UPST","Upstart Holdings","Financials"),
    ("TTD","Trade Desk Inc.","Technology"),("PUBM","PubMatic Inc.","Technology"),
    ("MGNI","Magnite Inc.","Technology"),("DV","DoubleVerify Holdings","Technology"),
]

VALUE_STATIC = [
    ("JPM","JPMorgan Chase","Financials"),("BAC","Bank of America","Financials"),
    ("WFC","Wells Fargo","Financials"),("C","Citigroup Inc.","Financials"),
    ("GS","Goldman Sachs","Financials"),("MS","Morgan Stanley","Financials"),
    ("USB","U.S. Bancorp","Financials"),("PNC","PNC Financial","Financials"),
    ("TFC","Truist Financial","Financials"),("COF","Capital One Financial","Financials"),
    ("AXP","American Express","Financials"),("DFS","Discover Financial","Financials"),
    ("BRK-B","Berkshire Hathaway","Financials"),("CB","Chubb Ltd.","Financials"),
    ("AIG","AIG Inc.","Financials"),("MET","MetLife Inc.","Financials"),
    ("PRU","Prudential Financial","Financials"),("AFL","Aflac Inc.","Financials"),
    ("XOM","Exxon Mobil","Energy"),("CVX","Chevron Corp.","Energy"),
    ("COP","ConocoPhillips","Energy"),("EOG","EOG Resources","Energy"),
    ("SLB","SLB (Schlumberger)","Energy"),("MPC","Marathon Petroleum","Energy"),
    ("VLO","Valero Energy","Energy"),("PSX","Phillips 66","Energy"),
    ("PXD","Pioneer Natural Resources","Energy"),("DVN","Devon Energy","Energy"),
    ("OXY","Occidental Petroleum","Energy"),("HAL","Halliburton Co.","Energy"),
    ("GE","GE Aerospace","Industrials"),("HON","Honeywell International","Industrials"),
    ("MMM","3M Co.","Industrials"),("CAT","Caterpillar Inc.","Industrials"),
    ("DE","Deere & Co.","Industrials"),("EMR","Emerson Electric","Industrials"),
    ("ETN","Eaton Corp.","Industrials"),("PH","Parker Hannifin","Industrials"),
    ("ITW","Illinois Tool Works","Industrials"),("ROK","Rockwell Automation","Industrials"),
    ("JNJ","Johnson & Johnson","Healthcare"),("PFE","Pfizer Inc.","Healthcare"),
    ("MRK","Merck & Co.","Healthcare"),("ABBV","AbbVie Inc.","Healthcare"),
    ("BMY","Bristol-Myers Squibb","Healthcare"),("AMGN","Amgen Inc.","Healthcare"),
    ("GILD","Gilead Sciences","Healthcare"),("BIIB","Biogen Inc.","Healthcare"),
    ("PG","Procter & Gamble","Consumer Staples"),("KO","Coca-Cola Co.","Consumer Staples"),
    ("PEP","PepsiCo Inc.","Consumer Staples"),("WMT","Walmart Inc.","Consumer Staples"),
    ("COST","Costco Wholesale","Consumer Staples"),("MO","Altria Group","Consumer Staples"),
    ("PM","Philip Morris","Consumer Staples"),("GIS","General Mills","Consumer Staples"),
    ("K","Kellanova","Consumer Staples"),("TSN","Tyson Foods","Consumer Staples"),
    ("NEE","NextEra Energy","Utilities"),("DUK","Duke Energy","Utilities"),
    ("SO","Southern Co.","Utilities"),("D","Dominion Energy","Utilities"),
    ("AEP","American Electric Power","Utilities"),("EXC","Exelon Corp.","Utilities"),
    ("PLD","Prologis Inc.","Real Estate"),("AMT","American Tower","Real Estate"),
    ("EQIX","Equinix Inc.","Real Estate"),("SPG","Simon Property Group","Real Estate"),
    ("O","Realty Income Corp.","Real Estate"),("WPC","W. P. Carey Inc.","Real Estate"),
    ("LIN","Linde PLC","Materials"),("APD","Air Products","Materials"),
    ("ECL","Ecolab Inc.","Materials"),("SHW","Sherwin-Williams","Materials"),
    ("NEM","Newmont Corp.","Materials"),("FCX","Freeport-McMoRan","Materials"),
]

# Russell 2000 representativo (500 small/mid caps diversificados)
RUSSELL2000_SAMPLE = [
    # Industrials
    ("ARCB","ArcBest Corp.","Industrials"),("AEIS","Advanced Energy Industries","Technology"),
    ("ASTE","Astec Industries","Industrials"),("ATSG","Air Transport Services","Industrials"),
    ("AVAV","AeroVironment Inc.","Industrials"),("BWXT","BWX Technologies","Industrials"),
    ("CACI","CACI International","Technology"),("CATO","Cato Corp.","Consumer Discretionary"),
    ("CEVA","CEVA Inc.","Technology"),("CLFD","Clearfield Inc.","Technology"),
    ("CMCO","Columbus McKinnon","Industrials"),("CNXN","PC Connection Inc.","Technology"),
    ("DAN","Dana Inc.","Consumer Discretionary"),("DXPE","DXP Enterprises","Industrials"),
    ("ENR","Energizer Holdings","Consumer Staples"),("ENVA","Enova International","Financials"),
    ("EPC","Edgewell Personal Care","Consumer Staples"),("EPAC","Enerpac Tool Group","Industrials"),
    ("ESE","ESCO Technologies","Technology"),("ETON","Eton Pharmaceuticals","Healthcare"),
    ("EVTC","EVERTEC Inc.","Technology"),("EXPO","Exponent Inc.","Industrials"),
    ("FARO","FARO Technologies","Technology"),("FCFS","FirstCash Holdings","Financials"),
    ("FFIN","Cullen/Frost Bankers","Financials"),("FISI","Financial Institutions","Financials"),
    ("FLGT","Fulgent Genetics","Healthcare"),("FORM","FormFactor Inc.","Technology"),
    ("FOXF","Fox Factory Holding","Consumer Discretionary"),("FUL","H.B. Fuller Co.","Materials"),
    ("GKOS","Glaukos Corp.","Healthcare"),("GMED","Globus Medical","Healthcare"),
    ("GPOR","Gulfport Energy","Energy"),("GRPN","Groupon Inc.","Consumer Discretionary"),
    ("HAFC","Hanmi Financial","Financials"),("HALO","Halozyme Therapeutics","Healthcare"),
    ("HBCP","HomeBank Texas","Financials"),("HCI","HCI Group","Financials"),
    ("HCKT","Hackett Group","Technology"),("HELE","Helen of Troy","Consumer Discretionary"),
    ("HIBB","Hibbett Inc.","Consumer Discretionary"),("HIW","Highwoods Properties","Real Estate"),
    ("HLX","Helix Energy Solutions","Energy"),("HMST","HomeStreet Inc.","Financials"),
    ("HONE","HarborOne Bancorp","Financials"),("HRMY","Harmony Biosciences","Healthcare"),
    ("HSII","Heidrick & Struggles","Industrials"),("HTLD","Heartland Express","Industrials"),
    ("HUBG","Hub Group Inc.","Industrials"),("HURN","Huron Consulting","Industrials"),
    ("IART","Integra LifeSciences","Healthcare"),("IBCP","Independent Bank Group","Financials"),
    ("IBP","Installed Building Products","Industrials"),("ICFI","ICF International","Industrials"),
    ("IDCC","InterDigital Inc.","Technology"),("IIIN","Insteel Industries","Materials"),
    ("IIIV","i3 Verticals","Technology"),("INDB","Independent Bank Corp.","Financials"),
    ("INVA","Innoviva Inc.","Healthcare"),("IOSP","Innospec Inc.","Materials"),
    ("IPAR","Inter Parfums","Consumer Staples"),("IRBT","iRobot Corp.","Technology"),
    ("IRDM","Iridium Communications","Communication Services"),("IRET","Investors Real Estate","Real Estate"),
    ("IRMD","IRadimed Corp.","Healthcare"),("ISEE","IVERIC bio","Healthcare"),
    ("ISNS","Image Sensing Systems","Technology"),("ISTR","Investar Holding","Financials"),
    ("JACK","Jack in the Box","Consumer Discretionary"),("JBSS","John B. Sanfilippo","Consumer Staples"),
    ("JBTM","John Bean Technologies","Industrials"),("JELD","JELD-WEN Holding","Industrials"),
    ("JFIN","Jiayin Group","Financials"),("JJSF","J&J Snack Foods","Consumer Staples"),
    ("JKHY","Jack Henry & Associates","Technology"),("JMSB","John Marshall Bancorp","Financials"),
    ("JOBY","Joby Aviation","Industrials"),("JOHNY","Johnson Electric","Industrials"),
    ("KELYA","Kelly Services","Industrials"),("KFRC","Kforce Inc.","Industrials"),
    ("KIN","Kindred Biosciences","Healthcare"),("KINS","Kingstone Companies","Financials"),
    ("KLIC","Kulicke and Soffa","Technology"),("KMPR","Kemper Corp.","Financials"),
    ("KMT","Kennametal Inc.","Industrials"),("KNTK","Kinetik Holdings","Energy"),
    ("KOP","Koppers Holdings","Materials"),("KROS","Keros Therapeutics","Healthcare"),
    ("KRYS","Krystal Biotech","Healthcare"),("KTOS","Kratos Defense","Industrials"),
    ("KVYO","Klaviyo Inc.","Technology"),("LANC","Lancaster Colony","Consumer Staples"),
    ("LBAY","Leatherback Long/Short Alternative","Financials"),("LCII","LCI Industries","Consumer Discretionary"),
    ("LCNB","LCNB Corp.","Financials"),("LCUT","Lifetime Brands","Consumer Discretionary"),
    ("LKFN","Lakeland Financial","Financials"),("LMAT","LeMaitre Vascular","Healthcare"),
    ("LMNX","Luminex Corp.","Healthcare"),("LMT","Lockheed Martin","Industrials"),
    ("LNTH","Lantheus Holdings","Healthcare"),("LOVE","Lovesac Co.","Consumer Discretionary"),
    ("LQDT","Liquidity Services","Consumer Discretionary"),("LRFC","Logan Ridge Financial","Financials"),
    ("LSCC","Lattice Semiconductor","Technology"),("LSTR","Landstar System","Industrials"),
    ("LVOX","LiveVox Holdings","Technology"),("LWLG","Lightwave Logic","Technology"),
    ("LYTS","LSI Industries","Industrials"),("MAIA","MAIA Maritime","Industrials"),
    ("MATX","Matson Inc.","Industrials"),("MBCN","Mercantile Bankshares","Financials"),
    ("MBWM","Mercantile Bank Corp.","Financials"),("MCBC","Mackinac Savings Bank","Financials"),
    ("MCBS","MetroCity Bankshares","Financials"),("MCFT","MasterCraft Boat","Consumer Discretionary"),
    ("MCRB","Seres Therapeutics","Healthcare"),("MDVX","Medavail Holdings","Healthcare"),
    ("MGEE","MGE Energy","Utilities"),("MGNX","MacroGenics Inc.","Healthcare"),
    ("MGY","Magnolia Oil & Gas","Energy"),("MHLD","Maiden Holdings","Financials"),
    ("MITK","Mitek Systems","Technology"),("MKSI","MKS Instruments","Technology"),
    ("MLKN","MillerKnoll Inc.","Consumer Discretionary"),("MMSI","Merit Medical Systems","Healthcare"),
    ("MNRO","Monro Inc.","Consumer Discretionary"),("MNSB","MainStreet Bankshares","Financials"),
    ("MODG","Acushnet Holdings","Consumer Discretionary"),("MODN","Model N Inc.","Technology"),
    ("MOFG","MidWestOne Financial","Financials"),("MORI","Mori Hills REIT","Real Estate"),
    ("MPAA","Motorcar Parts of America","Consumer Discretionary"),("MPB","Mid Penn Bancorp","Financials"),
    ("MPWR","Monolithic Power Systems","Technology"),("MRCY","Mercury Systems","Technology"),
    ("MRTN","Marten Transport","Industrials"),("MSBI","Midland States Bancorp","Financials"),
    ("MSEX","Middlesex Water","Utilities"),("MSTR","MicroStrategy Inc.","Technology"),
    ("MTDR","Matador Resources","Energy"),("MTRN","Materion Corp.","Materials"),
    ("MTRX","Matrix Service Co.","Industrials"),("MTSC","MTS Systems","Industrials"),
    ("NARI","Inari Medical","Healthcare"),("NATR","Nature's Sunshine","Consumer Staples"),
    ("NBTB","NBT Bancorp","Financials"),("NCBS","Nicolet Bankshares","Financials"),
    ("NCSM","NCS Multistage Holdings","Energy"),("NEOG","Neogen Corp.","Healthcare"),
    ("NFBK","Northfield Bancorp","Financials"),("NFYS","Enphase Energy","Technology"),
    ("NMIH","NMI Holdings","Financials"),("NNBR","NN Inc.","Industrials"),
    ("NOG","Northern Oil and Gas","Energy"),("NRDS","NerdWallet Inc.","Financials"),
    ("NRUC","National Rural Utilities","Utilities"),("NSTG","NanoString Technologies","Healthcare"),
    ("NTGR","NETGEAR Inc.","Technology"),("NTST","NETSTREIT Corp.","Real Estate"),
    ("NVAX","Novavax Inc.","Healthcare"),("NVEC","NVE Corp.","Technology"),
    ("NVR","NVR Inc.","Consumer Discretionary"),("NWBI","Northwest Bancshares","Financials"),
    ("NWPX","Northwest Pipe Co.","Industrials"),("NYCB","New York Community Bancorp","Financials"),
    ("OBT","Orange County Bancorp","Financials"),("OCFC","OceanFirst Financial","Financials"),
    ("OCGN","Ocugen Inc.","Healthcare"),("OCSL","Oaktree Specialty Lending","Financials"),
    ("OCUP","Ocuphire Pharma","Healthcare"),("ODP","ODP Corp.","Consumer Discretionary"),
    ("ODSA","Odesa","Technology"),("OESX","Orion Energy Systems","Industrials"),
    ("OFIX","Orthofix Medical","Healthcare"),("OFSS","Oracle Financial Services","Technology"),
    ("OGS","ONE Gas Inc.","Utilities"),("OTIC","Otonomo Technologies","Technology"),
    ("OTTR","Otter Tail Corp.","Utilities"),("OVID","Ovid Therapeutics","Healthcare"),
    ("OXLC","Oxford Lane Capital","Financials"),("OXM","Oxford Industries","Consumer Discretionary"),
    ("OYLD","OYL Technologies","Technology"),("OZSC","Ozinga","Industrials"),
    ("PAHC","Phibro Animal Health","Healthcare"),("PANA","Panacea Acquisition","Financials"),
    ("PANL","Pangaea Logistics","Industrials"),("PARR","Par Pacific Holdings","Energy"),
    ("PATK","Patrick Industries","Consumer Discretionary"),("PAYO","Payoneer Global","Financials"),
    ("PBHC","Pathfinder Bancorp","Financials"),("PBPB","Potbelly Corp.","Consumer Discretionary"),
    ("PCRX","Pacira BioSciences","Healthcare"),("PCVX","Vaxcyte Inc.","Healthcare"),
    ("PDCO","Patterson Companies","Healthcare"),("PDFS","PDF Solutions","Technology"),
    ("PDGE","Perdoceo Education","Consumer Discretionary"),("PFBC","Preferred Bank","Financials"),
    ("PFIS","Peoples Financial Services","Financials"),("PFSI","PennyMac Financial","Financials"),
    ("PGNY","Progyny Inc.","Healthcare"),("PHAT","Phathom Pharmaceuticals","Healthcare"),
    ("PHIO","Phio Pharmaceuticals","Healthcare"),("PIRS","Pieris Pharmaceuticals","Healthcare"),
    ("PKBK","Parke Bancorp","Financials"),("PKOH","Park-Ohio Holdings","Industrials"),
    ("PLAB","Photronics Inc.","Technology"),("PLAY","Dave & Buster's","Consumer Discretionary"),
    ("PLBY","PLBY Group","Consumer Discretionary"),("PLXS","Plexus Corp.","Technology"),
    ("PMTS","CPI Aerostructures","Industrials"),("PNFP","Pinnacle Financial Partners","Financials"),
    ("PNRG","PrimeEnergy Resources","Energy"),("PNTM","Pontem Corp.","Technology"),
    ("POWL","Powell Industries","Industrials"),("PPBI","Pacific Premier Bancorp","Financials"),
    ("PPBT","Purple Biotech","Healthcare"),("PPTA","Perpetua Resources","Materials"),
    ("PRAA","PRA Group","Financials"),("PRDO","Perdoceo Education","Consumer Discretionary"),
    ("PRGS","Progress Software","Technology"),("PRIM","Primoris Services","Industrials"),
    ("PRLD","Prelude Therapeutics","Healthcare"),("PROF","Profound Medical","Healthcare"),
    ("PRPH","ProPhase Labs","Healthcare"),("PRPL","Purple Innovation","Consumer Discretionary"),
    ("PRQR","ProQR Therapeutics","Healthcare"),("PRTK","Paratek Pharmaceuticals","Healthcare"),
    ("PRTS","CarParts.com Inc.","Consumer Discretionary"),("PTCT","PTC Therapeutics","Healthcare"),
    ("PTGX","Protagonist Therapeutics","Healthcare"),("PTLO","Portillo's Inc.","Consumer Discretionary"),
    ("PVAC","Penn Virginia Corp.","Energy"),("PWOD","Penns Woods Bancorp","Financials"),
    ("PYCR","Paycor HCM Inc.","Technology"),("QNST","QuinStreet Inc.","Technology"),
    ("QRHC","Quest Resource Holding","Industrials"),("RRBI","Red River Bancshares","Financials"),
    ("RVSB","Riverview Bancorp","Financials"),("RYAM","Rayonier Advanced Materials","Materials"),
    ("SAFE","Safehold Inc.","Real Estate"),("SAIA","Saia Inc.","Industrials"),
    ("SAMG","Silvercrest Asset Management","Financials"),("SANM","Sanmina Corp.","Technology"),
    ("SASR","Sandy Spring Bancorp","Financials"),("SAVA","Cassava Sciences","Healthcare"),
    ("SBCF","Seacoast Banking","Financials"),("SBFG","SB Financial Group","Financials"),
    ("SBOW","SilverBow Resources","Energy"),("SBSI","Southside Bancshares","Financials"),
    ("SCHL","Scholastic Corp.","Consumer Discretionary"),("SCWX","SecureWorks Corp.","Technology"),
    ("SHEN","Shenandoah Telecom","Communication Services"),("SHYF","Shyft Group","Industrials"),
    ("SIBN","SI-BONE Inc.","Healthcare"),("SIGA","SIGA Technologies","Healthcare"),
    ("SIGI","Selective Insurance","Financials"),("SILK","Silk Road Medical","Healthcare"),
    ("SIMO","Silicon Motion Technology","Technology"),("SINT","Sintx Technologies","Materials"),
    ("SITM","SiTime Corp.","Technology"),("SKYW","SkyWest Inc.","Industrials"),
    ("SLCA","U.S. Silica Holdings","Energy"),("SLNG","Stabilis Solutions","Energy"),
    ("SLP","Simulations Plus","Technology"),("SMBC","Southern Missouri Bancorp","Financials"),
    ("SMBK","SmartFinancial Bancshares","Financials"),("SMCI","Super Micro Computer","Technology"),
    ("SMLR","Semler Scientific","Healthcare"),("SMPL","Simply Good Foods","Consumer Staples"),
    ("SNBR","Sleep Number Corp.","Consumer Discretionary"),("SNEX","StoneX Group","Financials"),
    ("SNFCA","Security National Financial","Financials"),("SNOA","Sonoma Pharmaceuticals","Healthcare"),
    ("SPFI","South Plains Financial","Financials"),("SPNS","Sapiens International","Technology"),
    ("SPOK","Spok Holdings","Communication Services"),("SPRC","SciSparc Ltd.","Healthcare"),
    ("SPTN","SpartanNash Co.","Consumer Staples"),("SPWH","Sportsman's Warehouse","Consumer Discretionary"),
    ("SQFT","Presidio Property Trust","Real Estate"),("SRDX","Surmodics Inc.","Healthcare"),
    ("SRGA","Surgalign Holdings","Healthcare"),("SRPT","Sarepta Therapeutics","Healthcare"),
    ("SSTI","ShotSpotter Inc.","Technology"),("SSYS","Stratasys Ltd.","Technology"),
    ("STAA","STAAR Surgical","Healthcare"),("STAR","iStar Inc.","Real Estate"),
    ("STBA","S&T Bancorp","Financials"),("STGW","Stagwell Inc.","Communication Services"),
    ("STRA","Strategic Education","Consumer Discretionary"),("STRM","Streamline Health","Healthcare"),
    ("STRS","Stratus Properties","Real Estate"),("STXS","Stereotaxis Inc.","Healthcare"),
    ("SUMO","Sumo Logic","Technology"),("SUPN","Supernus Pharmaceuticals","Healthcare"),
    ("SWI","SolarWinds Corp.","Technology"),("SWKH","SWK Holdings","Financials"),
    ("SWSB","Solid Biosciences","Healthcare"),("SWTX","SpringWorks Therapeutics","Healthcare"),
    ("SYBT","Stock Yards Financial","Financials"),("SYRS","Syros Pharmaceuticals","Healthcare"),
    ("TALO","Talos Energy Inc.","Energy"),("TAST","Carrols Restaurant Group","Consumer Discretionary"),
    ("TCBK","TriCo Bancshares","Financials"),("TCMD","Tactile Systems Technology","Healthcare"),
    ("TCNNF","Trulieve Cannabis","Healthcare"),("TELA","TELA Bio Inc.","Healthcare"),
    ("TELL","Tellurian Inc.","Energy"),("TENB","Tenable Holdings","Technology"),
    ("TGTX","TG Therapeutics","Healthcare"),("THFF","First Financial Corp.","Financials"),
    ("TILE","Interface Inc.","Consumer Discretionary"),("TMCI","Treace Medical Concepts","Healthcare"),
    ("TMDX","TransMedics Group","Healthcare"),("TMNX","Terminix Global Holdings","Consumer Discretionary"),
    ("TNDM","Tandem Diabetes Care","Healthcare"),("TOWN","Towne Bank","Financials"),
    ("TPVG","TriplePoint Venture Growth","Financials"),("TPVW","Trevena Inc.","Healthcare"),
    ("TRDA","Entrada Therapeutics","Healthcare"),("TREE","LendingTree Inc.","Financials"),
    ("TREK","Haynes International","Materials"),("TRMK","Trustmark Corp.","Financials"),
    ("TRNO","Terreno Realty","Real Estate"),("TRNS","Transcat Inc.","Technology"),
    ("TROW","T. Rowe Price","Financials"),("TRST","TrustCo Bancorp","Financials"),
    ("TRUE","TrueCar Inc.","Consumer Discretionary"),("TRUP","Trupanion Inc.","Financials"),
    ("TTGT","TechTarget Inc.","Technology"),("TUEM","Tuesday Morning Corp.","Consumer Discretionary"),
    ("TUNE","Antenna Software","Technology"),("TUSK","Mammoth Energy Services","Energy"),
    ("TVCX","Techvision Corp.","Technology"),("TVTY","Tivity Health","Healthcare"),
    ("TWIN","Twin Disc","Industrials"),("TWKS","Thoughtworks Holding","Technology"),
    ("TWLO","Twilio Inc.","Technology"),("TZOO","Travelzoo","Consumer Discretionary"),
    ("UBCP","United Bancorp","Financials"),("UBFO","United Security Bancshares","Financials"),
    ("UBSI","United Bankshares","Financials"),("UCBI","United Community Banks","Financials"),
    ("UCTT","Ultra Clean Holdings","Technology"),("UEIC","Universal Electronics","Technology"),
    ("UFCS","United Fire Group","Financials"),("UFI","Unifi Inc.","Consumer Discretionary"),
    ("UFPI","UFP Technologies","Industrials"),("UFPT","UFP Technologies","Industrials"),
    ("ULCC","Frontier Group Holdings","Industrials"),("UMBF","UMB Financial Corp.","Financials"),
    ("UNFI","United Natural Foods","Consumer Staples"),("UNIT","Uniti Group","Communication Services"),
    ("UNVR","Univar Solutions","Materials"),("UPLD","Upland Software","Technology"),
    ("UPH","United Physicians Healthcare","Healthcare"),("UPWK","Upwork Inc.","Technology"),
    ("URBN","Urban Outfitters","Consumer Discretionary"),("URG","Ur-Energy Inc.","Energy"),
    ("USAK","USA Truck","Industrials"),("USBI","United Security Bancshares","Financials"),
    ("USCF","US Commodity Funds","Financials"),("USEG","U.S. Energy Corp.","Energy"),
    ("USNA","USANA Health Sciences","Consumer Staples"),("UTHR","United Therapeutics","Healthcare"),
    ("UTMD","Utah Medical Products","Healthcare"),("UTSI","UTStarcom Holdings","Technology"),
    ("VABK","Virginia National Financial","Financials"),("VALN","Valneva SE","Healthcare"),
    ("VBIV","VBI Vaccines","Healthcare"),("VBKR","Valley Republic Bancorp","Financials"),
    ("VCNX","Vaccinex Inc.","Healthcare"),("VECO","Veeco Instruments","Technology"),
    ("VERY","Vericity Inc.","Financials"),("VGR","Vector Group","Consumer Staples"),
    ("VIAV","Viavi Solutions","Technology"),("VICI","VICI Properties","Real Estate"),
    ("VIEW","View Inc.","Technology"),("VIRC","Virco Manufacturing","Consumer Discretionary"),
    ("VLDR","Velodyne Lidar","Technology"),("VLGEA","Village Super Market","Consumer Staples"),
    ("VLY","Valley National Bancorp","Financials"),("VMEO","Vimeo Inc.","Technology"),
    ("VNDA","Vanda Pharmaceuticals","Healthcare"),("VPG","Vishay Precision Group","Technology"),
    ("VREX","Varex Imaging","Technology"),("VRRM","Verra Mobility","Technology"),
    ("VSEC","VSE Corp.","Industrials"),("VYGR","Voyager Therapeutics","Healthcare"),
    ("WABC","Westamerica Bancorporation","Financials"),("WAFD","WaFd Inc.","Financials"),
    ("WASH","Washington Trust Bancorp","Financials"),("WATT","Energous Corp.","Technology"),
    ("WAVE","Broadmark Realty Capital","Financials"),("WBHC","Wilson Bank Holding","Financials"),
    ("WDFC","WD-40 Co.","Consumer Staples"),("WERN","Werner Enterprises","Industrials"),
    ("WETF","WisdomTree Investments","Financials"),("WEYS","Weyco Group","Consumer Discretionary"),
    ("WFCF","Where Food Comes From","Consumer Staples"),("WINA","Winmark Corp.","Consumer Discretionary"),
    ("WOR","Worthington Industries","Materials"),("WRBY","Warby Parker","Consumer Discretionary"),
    ("WSBC","WesBanco Inc.","Financials"),("WSBF","Waterstone Financial","Financials"),
    ("WSFS","WSFS Financial Corp.","Financials"),("WTBA","West Bancorporation","Financials"),
    ("WVVI","Willamette Valley Vineyards","Consumer Staples"),("XAIR","Beyond Air Inc.","Healthcare"),
    ("XBIO","Xenetic Biosciences","Healthcare"),("XCUR","Exicure Inc.","Healthcare"),
    ("XFOR","X4 Pharmaceuticals","Healthcare"),("XNCR","Xencor Inc.","Healthcare"),
    ("XPEL","XPEL Inc.","Consumer Discretionary"),("XPLR","Xplore Technologies","Technology"),
    ("XTLB","XTL Biopharmaceuticals","Healthcare"),("XXII","22nd Century Group","Consumer Staples"),
    ("YCBD","cbdMD Inc.","Healthcare"),("YORW","York Water Co.","Utilities"),
    ("YRCW","Yellow Corp.","Industrials"),("ZEUS","Olympic Steel","Materials"),
    ("ZFOX","ZeroFox Holdings","Technology"),("ZION","Zions Bancorporation","Financials"),
    ("ZNTL","Zentalis Pharmaceuticals","Healthcare"),("ZSAN","Zosano Pharma","Healthcare"),
    ("ZYXI","Zynex Medical","Healthcare"),
]

# S&P MidCap 400 representativo
MIDCAP400_SAMPLE = [
    ("AAN","Aaron's Holdings","Consumer Discretionary"),("ABG","Asbury Automotive","Consumer Discretionary"),
    ("ABM","ABM Industries","Industrials"),("ACHC","Acadia Healthcare","Healthcare"),
    ("ACM","AECOM","Industrials"),("AGL","agilon health","Healthcare"),
    ("AIT","Applied Industrial Technologies","Industrials"),("AKR","Acadia Realty Trust","Real Estate"),
    ("ALK","Alaska Air Group","Industrials"),("ALLE","Allegion PLC","Industrials"),
    ("AMKR","Amkor Technology","Technology"),("AMR","Alpha Metallurgical Resources","Materials"),
    ("AN","AutoNation Inc.","Consumer Discretionary"),("ANF","Abercrombie & Fitch","Consumer Discretionary"),
    ("APLE","Apple Hospitality REIT","Real Estate"),("ARI","Apollo Commercial Real Estate","Real Estate"),
    ("AROC","Archrock Inc.","Energy"),("ATRO","Astronics Corp.","Industrials"),
    ("ATR","AptarGroup Inc.","Materials"),("ATUS","Altice USA","Communication Services"),
    ("AVT","Avnet Inc.","Technology"),("AXNX","Axonics Inc.","Healthcare"),
    ("AXS","Axis Capital Holdings","Financials"),("AZEK","AZEK Co.","Industrials"),
    ("BAH","Booz Allen Hamilton","Industrials"),("BC","Brunswick Corp.","Consumer Discretionary"),
    ("BCPC","Balchem Corp.","Materials"),("BDN","Brandywine Realty","Real Estate"),
    ("BERY","Berry Global Group","Materials"),("BHF","Brighthouse Financial","Financials"),
    ("BHLB","Berkshire Hills Bancorp","Financials"),("BIO","Bio-Rad Laboratories","Healthcare"),
    ("BKH","Black Hills Corp.","Utilities"),("BKKT","Bakkt Holdings","Financials"),
    ("BL","BlackLine Inc.","Technology"),("BMI","Badger Meter","Technology"),
    ("BOH","Bank of Hawaii","Financials"),("BRC","Brady Corp.","Industrials"),
    ("BRX","Brixmor Property Group","Real Estate"),("BSY","Bentley Systems","Technology"),
    ("BVS","Bioventus Inc.","Healthcare"),("BWA","BorgWarner Inc.","Consumer Discretionary"),
    ("BY","Byline Bancorp","Financials"),("BYD","Boyd Gaming","Consumer Discretionary"),
    ("CABO","Cable One Inc.","Communication Services"),("CADE","Cadence Bank","Financials"),
    ("CAKE","Cheesecake Factory","Consumer Discretionary"),("CALM","Cal-Maine Foods","Consumer Staples"),
    ("CBT","Cabot Corp.","Materials"),("CC","Chemours Co.","Materials"),
    ("CCOI","Cogent Communications","Communication Services"),("CFR","Cullen/Frost Bankers","Financials"),
    ("CGNX","Cognex Corp.","Technology"),("CHE","Chemed Corp.","Healthcare"),
    ("CHRD","Chord Energy","Energy"),("CHX","ChampionX Corp.","Energy"),
    ("CIR","CIRCOR International","Industrials"),("CIVI","Civitas Resources","Energy"),
    ("CKH","SEACOR Holdings","Industrials"),("CLFAX","Columbia Large Cap Growth","Financials"),
    ("CLH","Clean Harbors","Industrials"),("CMC","Commercial Metals","Materials"),
    ("CNK","Cinemark Holdings","Communication Services"),("CNO","CNO Financial Group","Financials"),
    ("COHU","Cohu Inc.","Technology"),("COLM","Columbia Sportswear","Consumer Discretionary"),
    ("CPF","Central Pacific Financial","Financials"),("CR","Crane Holdings","Industrials"),
    ("CRGY","Crescent Energy","Energy"),("CRS","Carpenter Technology","Materials"),
    ("CSL","Carlisle Companies","Industrials"),("CW","Curtiss-Wright","Industrials"),
    ("CWEN","Clearway Energy","Utilities"),("CWT","California Water Service","Utilities"),
    ("DCOM","Dime Community Bancshares","Financials"),("DDS","Dillard's Inc.","Consumer Discretionary"),
    ("DEI","Douglas Emmett","Real Estate"),("DKS","Dick's Sporting Goods","Consumer Discretionary"),
    ("DLB","Dolby Laboratories","Technology"),("DNOW","NOW Inc.","Industrials"),
    ("DRH","DiamondRock Hospitality","Real Estate"),("DRVN","Driven Brands Holdings","Consumer Discretionary"),
    ("DSP","Viant Technology","Technology"),("DY","Dycom Industries","Industrials"),
    ("EAT","Brinker International","Consumer Discretionary"),("EFC","Ellington Financial","Financials"),
    ("EGP","EastGroup Properties","Real Estate"),("ELVN","Enliven Therapeutics","Healthcare"),
    ("EMCF","Emclaire Financial","Financials"),("ENS","EnerSys","Industrials"),
    ("ENV","Envestnet Inc.","Technology"),("EPC","Edgewell Personal Care","Consumer Staples"),
    ("EPRT","Essential Properties Realty","Real Estate"),("ESI","Element Solutions","Materials"),
    ("EVRI","Everi Holdings","Consumer Discretionary"),("EXP","Eagle Materials","Materials"),
    ("EXPI","eXp World Holdings","Real Estate"),("FAF","First American Financial","Financials"),
    ("FBHS","Fortune Brands Innovations","Consumer Discretionary"),("FHI","Federated Hermes","Financials"),
    ("FL","Foot Locker","Consumer Discretionary"),("FLS","Flowserve Corp.","Industrials"),
    ("FNB","FNB Corp.","Financials"),("FR","First Industrial Realty","Real Estate"),
    ("G","Genpact Ltd.","Technology"),("GATX","GATX Corp.","Industrials"),
    ("GBTG","Global Business Travel Group","Industrials"),("GEF","Greif Inc.","Materials"),
    ("GFF","Griffon Corp.","Industrials"),("GHM","Graham Corp.","Industrials"),
    ("GMS","GMS Inc.","Industrials"),("GNRC","Generac Holdings","Industrials"),
    ("GP","GreenPower Motor","Industrials"),("GPK","Graphic Packaging","Materials"),
    ("GPRE","Green Plains Inc.","Energy"),("GT","Goodyear Tire & Rubber","Consumer Discretionary"),
    ("GTY","Getty Realty","Real Estate"),("GVA","Granite Construction","Industrials"),
    ("HAE","Haemonetics Corp.","Healthcare"),("HAYW","Hayward Holdings","Industrials"),
    ("HBI","Hanesbrands Inc.","Consumer Discretionary"),("HCC","Warrior Met Coal","Materials"),
    ("HCSG","Healthcare Services Group","Healthcare"),("HEES","H&E Equipment Services","Industrials"),
    ("HGV","Hilton Grand Vacations","Consumer Discretionary"),("HL","Hecla Mining","Materials"),
    ("HP","Helmerich & Payne","Energy"),("HPP","Hudson Pacific Properties","Real Estate"),
    ("HR","Healthcare Realty Trust","Real Estate"),("HRB","H&R Block","Consumer Discretionary"),
    ("HRMY","Harmony Biosciences","Healthcare"),("HUN","Huntsman Corp.","Materials"),
    ("HXL","Hexcel Corp.","Materials"),("IAA","IAA Inc.","Industrials"),
    ("IBP","Installed Building Products","Industrials"),("ICUI","ICU Medical","Healthcare"),
    ("IDA","IDACORP Inc.","Utilities"),("IDCC","InterDigital Inc.","Technology"),
    ("IIPR","Innovative Industrial Properties","Real Estate"),("IMVT","Immunovant Inc.","Healthcare"),
    ("INN","Summit Hotel Properties","Real Estate"),("INOD","Innodata Inc.","Technology"),
    ("INSP","Inspire Medical Systems","Healthcare"),("INST","Instructure Holdings","Technology"),
    ("IOSP","Innospec Inc.","Materials"),("IQV","IQVIA Holdings","Healthcare"),
    ("ITGR","Integer Holdings","Healthcare"),("JACK","Jack in the Box","Consumer Discretionary"),
    ("JAMF","Jamf Holding","Technology"),("JBI","Janus International Group","Industrials"),
    ("JOE","St. Joe Co.","Real Estate"),("JOBY","Joby Aviation","Industrials"),
    ("KBH","KB Home","Consumer Discretionary"),("KELYA","Kelly Services","Industrials"),
    ("KFY","Korn Ferry","Industrials"),("KMT","Kennametal Inc.","Industrials"),
    ("KRC","Kilroy Realty","Real Estate"),("KSS","Kohl's Corp.","Consumer Discretionary"),
    ("KTB","Kontoor Brands","Consumer Discretionary"),("LAD","Lithia Motors","Consumer Discretionary"),
    ("LANC","Lancaster Colony","Consumer Staples"),("LKQ","LKQ Corp.","Consumer Discretionary"),
    ("LNC","Lincoln National","Financials"),("LNTH","Lantheus Holdings","Healthcare"),
    ("LPX","Louisiana-Pacific","Materials"),("LRN","Stride Inc.","Consumer Discretionary"),
    ("LTC","LTC Properties","Real Estate"),("LUMN","Lumen Technologies","Communication Services"),
    ("LXP","LXP Industrial Trust","Real Estate"),("MATX","Matson Inc.","Industrials"),
    ("MCY","Mercury General","Financials"),("MDU","MDU Resources","Utilities"),
    ("MHO","M/I Homes","Consumer Discretionary"),("MIDD","Middleby Corp.","Industrials"),
    ("MMS","Maximus Inc.","Technology"),("MOD","Modine Manufacturing","Industrials"),
    ("MORN","Morningstar Inc.","Financials"),("MSGS","Madison Square Garden Sports","Communication Services"),
    ("MTG","MGIC Investment","Financials"),("MTH","Meritage Homes","Consumer Discretionary"),
    ("MUR","Murphy Oil","Energy"),("NAT","Nordic American Tankers","Energy"),
    ("NBTB","NBT Bancorp","Financials"),("NEU","NewMarket Corp.","Materials"),
    ("NHI","National Health Investors","Real Estate"),("NNN","National Retail Properties","Real Estate"),
    ("NOG","Northern Oil and Gas","Energy"),("NRC","National Research Corp.","Healthcare"),
    ("NRG","NRG Energy","Utilities"),("NSA","National Storage Affiliates","Real Estate"),
    ("NUS","Nu Skin Enterprises","Consumer Staples"),("NVT","nVent Electric","Industrials"),
    ("NWSA","News Corp. A","Communication Services"),("OFG","OFG Bancorp","Financials"),
    ("OGE","OGE Energy Corp.","Utilities"),("OII","Oceaneering International","Energy"),
    ("OLN","Olin Corp.","Materials"),("OPK","OPKO Health","Healthcare"),
    ("ORI","Old Republic International","Financials"),("OUT","Outfront Media","Communication Services"),
    ("OZK","Bank OZK","Financials"),("PBF","PBF Energy","Energy"),
    ("PCH","PotlatchDeltic Corp.","Real Estate"),("PDCE","PDC Energy","Energy"),
    ("PFGC","Performance Food Group","Consumer Staples"),("PHM","PulteGroup","Consumer Discretionary"),
    ("POR","Portland General Electric","Utilities"),("POST","Post Holdings","Consumer Staples"),
    ("PPBI","Pacific Premier Bancorp","Financials"),("PRA","ProAssurance Corp.","Financials"),
    ("PRG","PROG Holdings","Consumer Discretionary"),("PRGS","Progress Software","Technology"),
    ("PRIM","Primoris Services","Industrials"),("PSB","PS Business Parks","Real Estate"),
    ("PTC","PTC Inc.","Technology"),("PUMP","ProPetro Holding","Energy"),
    ("PVH","PVH Corp.","Consumer Discretionary"),("RAMP","LiveRamp Holdings","Technology"),
    ("RCM","R1 RCM Inc.","Healthcare"),("RDN","Radian Group","Financials"),
    ("REZI","Resideo Technologies","Technology"),("RHP","Ryman Hospitality Properties","Real Estate"),
    ("RIG","Transocean Ltd.","Energy"),("RKT","Rocket Companies","Financials"),
    ("RMBS","Rambus Inc.","Technology"),("RMD","ResMed Inc.","Healthcare"),
    ("RNG","RingCentral Inc.","Technology"),("ROIV","Roivant Sciences","Healthcare"),
    ("RRR","Red Rock Resorts","Consumer Discretionary"),("RXO","RXO Inc.","Industrials"),
    ("SAFE","Safehold Inc.","Real Estate"),("SAIA","Saia Inc.","Industrials"),
    ("SANM","Sanmina Corp.","Technology"),("SBCF","Seacoast Banking","Financials"),
    ("SCI","Service Corporation International","Consumer Discretionary"),("SEB","Seaboard Corp.","Consumer Staples"),
    ("SEE","Sealed Air Corp.","Materials"),("SITC","SITE Centers","Real Estate"),
    ("SLCA","U.S. Silica Holdings","Energy"),("SLG","SL Green Realty","Real Estate"),
    ("SM","SM Energy","Energy"),("SMTC","Semtech Corp.","Technology"),
    ("SNV","Synovus Financial","Financials"),("SSD","Simpson Manufacturing","Industrials"),
    ("SSTK","Shutterstock Inc.","Technology"),("STC","Stewart Information Services","Financials"),
    ("STNG","Scorpio Tankers","Energy"),("SUM","Summit Materials","Materials"),
    ("SUPN","Supernus Pharmaceuticals","Healthcare"),("SWX","Southwest Gas Holdings","Utilities"),
    ("TCBI","Texas Capital Bancshares","Financials"),("TGNA","TEGNA Inc.","Communication Services"),
    ("THS","TreeHouse Foods","Consumer Staples"),("TNL","Travel + Leisure","Consumer Discretionary"),
    ("TNET","TriNet Group","Industrials"),("TPH","Tri Pointe Homes","Consumer Discretionary"),
    ("TRMK","Trustmark Corp.","Financials"),("TRNO","Terreno Realty","Real Estate"),
    ("TROX","Tronox Holdings","Materials"),("TTC","Toro Co.","Industrials"),
    ("TTEC","TTEC Holdings","Technology"),("TVL","Tribune Media","Communication Services"),
    ("UHAL","U-Haul Holding","Industrials"),("UMPQ","Umpqua Holdings","Financials"),
    ("UNM","Unum Group","Financials"),("UPBD","Upbound Group","Consumer Discretionary"),
    ("URBN","Urban Outfitters","Consumer Discretionary"),("USPH","U.S. Physical Therapy","Healthcare"),
    ("VG","Vonage Holdings","Technology"),("VIRT","Virtu Financial","Financials"),
    ("VMI","Valmont Industries","Industrials"),("WEX","WEX Inc.","Technology"),
    ("WFRD","Weatherford International","Energy"),("WHR","Whirlpool Corp.","Consumer Discretionary"),
    ("WMS","Advanced Drainage Systems","Industrials"),("WOR","Worthington Industries","Materials"),
    ("WTS","Watts Water Technologies","Industrials"),("WWE","World Wrestling Entertainment","Communication Services"),
    ("XRAY","Dentsply Sirona","Healthcare"),("XRX","Xerox Holdings","Technology"),
    ("YETI","YETI Holdings","Consumer Discretionary"),("ZWS","Zurn Elkay Water Solutions","Industrials"),
]


# ─────────────────────────────────────────────────────────
# FUNCIÓN PRINCIPAL
# ─────────────────────────────────────────────────────────

def get_universe(universe: str = None) -> list:
    """
    Retorna lista de dicts: [{"ticker":..., "name":..., "sector":...}, ...]
    """
    u = (universe or CONFIG["universe"]).lower().strip()
    print(f"\n📋 Cargando universo: '{u}'")

    if u == "sp500":
        stocks = _fetch_sp500_github() or _fetch_sp500_wikipedia()
        if not stocks:
            print("  → Fallback S&P 100 estático")
            stocks = [_make_stock(*t) for t in SP100_STATIC]
        print(f"  ✓ {len(stocks)} tickers (S&P 500) — menor alpha de momentum esperado")

    elif u == "sp100":
        stocks = [_make_stock(*t) for t in SP100_STATIC]
        print(f"  ✓ {len(stocks)} tickers (S&P 100) — modo rápido")

    elif u == "midcap400":
        stocks = _fetch_sp400_ishares() or _fetch_sp400_wikipedia()
        if not stocks:
            stocks = [_make_stock(*t) for t in MIDCAP400_SAMPLE]
        print(f"  ✓ {len(stocks)} tickers (S&P MidCap 400) — sweet spot momentum+quality")

    elif u == "smallcap600":
        stocks = _fetch_sp600_ishares() or _fetch_sp600_wikipedia()
        if not stocks:
            stocks = [_make_stock(*t) for t in RUSSELL2000_SAMPLE[:300]]
        print(f"  ✓ {len(stocks)} tickers (S&P SmallCap 600) — más calidad que Russell 2000")

    elif u == "russell2000":
        stocks = _fetch_russell2000_ishares()
        if not stocks:
            print("  → Fallback a muestra estática Russell 2000")
            stocks = [_make_stock(*t) for t in RUSSELL2000_SAMPLE]
        print(f"  ✓ {len(stocks)} tickers (Russell 2000) — MEJOR universo para momentum")
        print("  ★ IC esperado más alto: menos cobertura institucional = más ineficiencia de precio")

    elif u == "russell1000":
        sp500 = _fetch_sp500_github() or _fetch_sp500_wikipedia() or [_make_stock(*t) for t in SP100_STATIC]
        mid   = _fetch_sp400_ishares() or _fetch_sp400_wikipedia() or [_make_stock(*t) for t in MIDCAP400_SAMPLE]
        stocks = list({s["ticker"]: s for s in sp500 + mid}.values())
        print(f"  ✓ {len(stocks)} tickers (Russell 1000) — quality factor fuerte")

    elif u == "nasdaq100":
        stocks = [_make_stock(*t) for t in NASDAQ100_STATIC]
        print(f"  ✓ {len(stocks)} tickers (Nasdaq 100) — mejor con holding <3 meses")

    elif u == "growth":
        stocks = [_make_stock(*t) for t in GROWTH_STATIC]
        print(f"  ✓ {len(stocks)} tickers (Growth universe)")

    elif u == "value":
        stocks = [_make_stock(*t) for t in VALUE_STATIC]
        print(f"  ✓ {len(stocks)} tickers (Value universe)")

    elif u == "sector_momentum":
        # Holdings de sectores con mejor momentum relativo (XLK, XLY, XLI, XLE)
        tech_tickers    = [s for s in NASDAQ100_STATIC if s[2] == "Technology"][:30]
        cd_tickers      = [s for s in SP100_STATIC     if s[2] == "Consumer Discretionary"][:20]
        ind_tickers     = [s for s in SP100_STATIC     if s[2] == "Industrials"][:20]
        energy_tickers  = [s for s in VALUE_STATIC     if s[2] == "Energy"][:20]
        stocks = [_make_stock(*t) for t in tech_tickers + cd_tickers + ind_tickers + energy_tickers]
        stocks = list({s["ticker"]: s for s in stocks}.values())
        print(f"  ✓ {len(stocks)} tickers (Sector Momentum — Tech+CD+Ind+Energy)")

    elif u == "custom":
        custom = CONFIG.get("custom_tickers", [])
        print(f"  [DEBUG] custom_tickers en CONFIG: {custom}")
        if not custom:
            print("  ✗ custom_tickers vacío — agrega tickers en el launcher o en config.py")
        # Intenta enriquecer con nombre y sector via yfinance (best-effort)
        enriched = []
        try:
            import yfinance as yf
            for ticker in custom:
                ticker = ticker.strip().upper()
                if not ticker:
                    continue
                try:
                    info = yf.Ticker(ticker).info
                    name   = info.get("shortName") or info.get("longName") or ticker
                    sector = info.get("sector") or ""
                    enriched.append(_make_stock(ticker, name, sector))
                except Exception:
                    enriched.append(_make_stock(ticker))
        except ImportError:
            enriched = [_make_stock(t.strip().upper()) for t in custom if t.strip()]
        stocks = enriched
        print(f"  ✓ {len(stocks)} tickers (Manual / Custom)")

    else:
        print(f"  ✗ Universo '{u}' no reconocido — usando sp100")
        stocks = [_make_stock(*t) for t in SP100_STATIC]

    # Limpiar duplicados
    seen   = set()
    clean  = []
    for s in stocks:
        t = s["ticker"]
        if t and t not in seen:
            seen.add(t)
            clean.append(s)

    return clean


def get_ticker_map(stocks: list) -> dict:
    """Retorna {ticker: {"name":..., "sector":...}}"""
    return {s["ticker"]: {"name": s.get("name", ""), "sector": s.get("sector", "")} for s in stocks}


def tickers_only(stocks: list) -> list:
    return [s["ticker"] for s in stocks]
