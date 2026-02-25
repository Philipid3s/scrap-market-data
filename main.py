import asyncio
import os
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

from fastapi import FastAPI, HTTPException
from playwright.async_api import async_playwright

app = FastAPI()


@app.get("/price/{code}")
async def get_price(code: str):
    """
    Get the current market price for a given stock code.
    Example: /price/Z74:SGX
    """
    url = f"https://www.google.com/finance/quote/{code}"

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        try:
            await page.goto(url, wait_until="networkidle", timeout=20000)
            # Anchor to the word "Today" which only appears once on the page,
            # in the daily change text (e.g. "+0.060 Today"), right next to the price.
            # This avoids the breadcrumb ticker (wrong DOM branch) and the currency
            # symbol issue (price shows as "$5.04", not a bare digit).
            price_text = await page.evaluate("""
                () => {
                    // Find the text node containing "Today"
                    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
                    let node, anchor = null;
                    while ((node = walker.nextNode())) {
                        if (/\\bToday\\b/.test(node.textContent)) {
                            anchor = node;
                            break;
                        }
                    }
                    if (!anchor) return null;

                    // Walk up until we find the container holding the main price
                    let container = anchor.parentElement;
                    for (let i = 0; i < 8; i++) {
                        if (!container) break;
                        let bestText = null, bestSize = 0;
                        for (const el of container.querySelectorAll('*')) {
                            if (el.children.length !== 0) continue;
                            const raw = el.innerText?.trim();
                            if (!raw) continue;
                            // Strip any leading currency symbols (e.g. "$", "S$", "€")
                            const numStr = raw.replace(/^[^\\d]+/, '').replace(/,/g, '');
                            if (!/^\\d+\\.?\\d*$/.test(numStr) || numStr.length > 12) continue;
                            const sz = parseFloat(window.getComputedStyle(el).fontSize);
                            if (sz > bestSize) { bestSize = sz; bestText = numStr; }
                        }
                        if (bestText && bestSize >= 20) return bestText;
                        container = container.parentElement;
                    }
                    return null;
                }
            """)
            if not price_text:
                raise ValueError("No price element found on page")
        except Exception as e:
            await browser.close()
            raise HTTPException(status_code=404, detail=f"Could not retrieve price for '{code}': {e}")

        await browser.close()

    # Strip currency symbols / whitespace and return raw string + cleaned float
    cleaned = price_text.strip().replace(",", "")
    # Remove any non-numeric prefix characters (e.g. "$", "S$", "€")
    numeric = "".join(c for c in cleaned if c.isdigit() or c == ".")

    return {
        "code": code,
        "price_raw": price_text.strip(),
        "price": float(numeric) if numeric else None,
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)

