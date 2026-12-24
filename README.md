# Twensa Finance — Live Tunisia Financial Data Feed

Zero-CPU, multi-source Python financial scraper for **Twensa.net** (`twensa-finance` WordPress Elementor plugin).

## Authoritative Data Sources (No Stale BVMT Web Scraping)
- **Indices & Session Volume**: Tunisie Valeurs live XML (`data.tunisievaleurs.com/ww2_marche.aspx`) — `TUNINDEX`, `TUNINDEX 20`, YTD/YoY, total volume.
- **All Listed Equities & Sectors**: TradingView Institutional Tunisia Feed (`scanner.tradingview.com/tunisia/scan`) — full ~68 stocks with OHLC, volume, turnover, market cap, P/E, dividend yield, 52W range, W/1M/3M/YTD/1Y returns, sector breadth.
- **OPCVM / SICAV Funds**: Tunisie Valeurs (`data.tunisievaleurs.com/ww2_vl.aspx`) — daily Net Asset Values (*Valeurs Liquidatives*).
- **Central Bank of Tunisia (BCT)**: `bct.gov.tn` — official interbank exchange rates, 3M/6M forward rates, Key Policy Rate (*Taux Directeur*), daily TM, 36-month historical TMM, Net Foreign Reserves (MD & days of imports), Treasury bills (BTA/BTC), Tourism receipts, Workers' remittances (TRE), External debt service.
- **Tunisian Banks & Exchange Bureaus FX**: Floussify (`floussify.com`) — live daily Buy (*Achat*) and Sell (*Vente*) rates across major Tunisian banks and licensed exchange bureaus for 12 currencies (outlier-filtered against BCT).
- **INS Tunisia**: `ins.tn` — official Inflation (IPC) & GDP growth (PIB).
- **Commodities & Global FX**: TradingView Global Spot — Gold (24K/22K/21K/18K per gram in TND), Silver, Brent Crude, WTI Crude, live TND crosses.

## Live Feed URL
`https://raw.githubusercontent.com/Walido85/finance/data/finance.json`
