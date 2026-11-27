# PriceWatch bot information

This page is for site administrators who saw `PriceWatch` in their server logs.

## What PriceWatch is

PriceWatch is a self-hosted, personal price tracker. Each installation fetches only the individual product pages that its own user added, about once every 6 hours per page. It is not a search engine, a crawler, or a public service.

## What it does

- Obeys `robots.txt` (product token `PriceWatch`, then `*`), including `Crawl-delay`.
- Sends at most one request at a time to your site, at least 5 seconds apart.
- Backs off when your site answers 429, and stops when it answers 403 or shows a CAPTCHA page.
- Never crawls, follows links, or discovers pages; it requests only URLs a user pasted in.
- Never runs JavaScript, uses proxies, or solves CAPTCHAs.
- Identifies itself honestly: `User-Agent: PriceWatch/1.0 (+https://github.com/HaziqKhawaja/PriceWatch/blob/main/docs/bot.md)`.

## How to opt out

Add this to your `robots.txt`:

```
User-agent: PriceWatch
Disallow: /
```

PriceWatch picks up the change within 24 hours. Answering with a 403 stops it immediately.

## Contact

Questions or complaints: open an issue at https://github.com/HaziqKhawaja/PriceWatch/issues.
