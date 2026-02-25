# scrap-market-data

A lightweight REST API that scrapes real-time stock prices from Google Finance using FastAPI and Playwright.

---

## Requirements

- Python 3.12+
- Virtual environment (`.venv`)

### Install dependencies

```bash
.venv/Scripts/pip install fastapi uvicorn playwright
.venv/Scripts/playwright install chromium
```

---

## Running the API

> **Important:** Always start via `python main.py`, not `uvicorn main:app` directly.
> This is required on Windows — see the [Windows note](#windows-proactoreventloop) below.

```bash
python main.py
```

The server starts at `http://0.0.0.0:8000`.

Interactive docs are available at `http://127.0.0.1:8000/docs`.

---

## Endpoint

### `GET /price/{code}`

Returns the current market price for a given stock code.

**URL format:** `TICKER:EXCHANGE`

| Parameter | Description | Example |
|-----------|-------------|---------|
| `code` | Stock ticker and exchange separated by `:` | `Z74:SGX`, `AAPL:NASDAQ` |

**Example request:**

```
GET /price/Z74:SGX
```

**Example response:**

```json
{
  "code": "Z74:SGX",
  "price_raw": "5.04",
  "price": 5.04
}
```

**Error response (invalid ticker):**

```json
{
  "detail": "Could not retrieve price for 'XYZ:SGX': No price element found on page"
}
```

---

## How it works

### 1. Browser launch

Playwright launches a headless Chromium browser and navigates to:

```
https://www.google.com/finance/quote/{code}
```

It waits for `networkidle` — meaning all network requests have settled — before attempting to read any data. This ensures the page's JavaScript-rendered content (including the price) is fully loaded.

### 2. Price extraction strategy

Google Finance obfuscates its CSS class names and changes them regularly to deter scraping. The approach here is **class-name-free** and relies on stable page semantics instead.

#### Why not use CSS class selectors?

Google Finance rotates class names like `.YMlKec.fxKbKc` frequently. Hardcoding them breaks silently whenever Google deploys a UI update.

#### Why not use the largest font on the page?

The top of every Google Finance page shows a live ticker bar with global market indices (Nikkei 225, SSE, SENSEX, etc.). These indices often have values in the tens of thousands and may render at the same or larger font size than the stock price being queried.

#### Why not anchor to the stock ticker in the breadcrumb?

Google Finance shows the ticker (e.g. `Z74 · SGX`) in a breadcrumb navigation element near the top. However, this breadcrumb is in a **different DOM branch** from the price — walking up the DOM from it never reaches the price container within a reasonable number of steps.

#### The actual approach: anchor to `"Today"`

The daily change row always displays text like `+0.060 Today`. The word **"Today"** is unique — it appears exactly once on the page, in the same DOM container as the main stock price.

The extraction algorithm:

1. Walk all text nodes in the document using a `TreeWalker`
2. Find the first node whose text contains the word `Today`
3. Starting from that node's parent element, walk **up** the DOM tree
4. At each level, scan all leaf elements (no children) for text that looks like a number after stripping any currency prefix (`$`, `S$`, `€`, etc.)
5. Return the number with the largest computed font size, once that font size reaches at least 20px — which is the main price

#### Currency prefix handling

The price is rendered as `$5.04` on the page (with a currency symbol). A pure digit regex would miss it. The extraction strips any leading non-digit characters before validating and returning the numeric value.

### 3. Response

The API returns:

- `price_raw` — the numeric string as extracted from the DOM (commas stripped, currency prefix removed)
- `price` — the same value parsed as a Python `float`
- `code` — the original query code echoed back

---

## Windows: ProactorEventLoop

On Windows, Python's default asyncio event loop (`SelectorEventLoop`) does **not** support subprocess creation. Playwright needs to spawn a Chromium subprocess, so it fails silently with a `NotImplementedError`.

**Fix:** Switch to `WindowsProactorEventLoopPolicy` before the event loop is created.

The catch is that if you run `uvicorn main:app` from the command line, uvicorn creates its event loop **before** importing `main.py`, so the policy change in `main.py` is too late.

The solution is to run the server programmatically:

```python
# main.py — top of file
import asyncio, sys
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

# ... app definition ...

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

When `python main.py` is run, the policy is set first, then `uvicorn.run()` creates its event loop — which now uses `ProactorEventLoop` and supports subprocesses correctly.
