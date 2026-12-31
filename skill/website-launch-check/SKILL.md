---
name: website-launch-check
description: Checks a website before it goes live and makes a one-page launch checklist for its owner, with what must be fixed first, what can wait a week, and what a person has to try by hand. Use it whenever somebody is about to launch, relaunch or move a website, or asks things like "is my site ready", "we go live tomorrow", "check the new site before I tell the client", "what did we forget", also when they only paste an address and mention a launch, a redesign, a new domain or a new host. Use it again after the fixes, to show what is done. Not for ranking advice or for judging a design.
---

# Website launch check

A launch goes wrong on small things that nobody looks at twice: the setting that hides the site from Google, a link back to the test site, two different prices for the same thing. A script finds the first two in seconds. The third one only somebody who reads finds, and that is you.

The result is one page, like the checklist card in a cockpit, that the owner can print, send on and tick off.

## Before you start

You need the address, and to know that the person owns the site or was asked to work on it. If neither is clear, ask. Also useful, but no reason to wait: is this the final address or a test address, and what should a visitor do there (book, buy, call)?

The check only reads. Never send a form, log in, place an order or change the site while you check.

## 1. Run the script

It needs Python 3.9 or newer and nothing else.

```bash
python3 scripts/check.py https://example.com --out findings.json
```

It opens up to 60 pages (`--max` changes that) and looks at about 30 points. Each finding in the file has an `id`, a `level`, and the places where it was found.

| level | meaning |
|---|---|
| `stop` | fix before launch |
| `soon` | fix in the first week |
| `ask` | only a person can check it |
| `fine` | checked, nothing to do |

If it says that the check cannot read the website (status 401, 403, 429 or 503), a firewall or a bot protection is turning the script away. Open the address with your web tool or a browser. If it loads there, the site is not down: go through the points by hand and say that the script was shut out.

If the script cannot reach the site because this computer may not open websites, say so. Then open the pages with whatever web tool you have and go through the same points by hand. Do not guess a result for a point that you could not check: leave it out and say which ones are missing.

If it reports pages with almost no text, JavaScript builds them. Look at those in a browser before you believe what the script says about their titles, headlines and links.

## 2. Read the pages yourself

Open every page that a visitor needs to do what the site is for, and at least the first page, one page of each kind, and the contact page. Read them as somebody who has never heard of the business. Look for what a script cannot see:

- Facts that do not agree between pages: prices, opening hours, phone numbers, addresses, names, dates.
- Dates that are over, offers that have ended, "coming soon".
- Promises that nobody can check, or reviews that look made up. Ask where they come from.
- Buttons whose words do not say what happens, or that promise something else than the next page shows.
- A page that ends without a next step.
- Spelling in headlines, names and buttons. Leave small matters of taste alone.
- Whatever the owner said the site is for: is it one tap away on a phone?

If you can take pictures of pages, look at the first page and the most important one at 390 pixels wide. Text that runs out of the screen, buttons that cover each other and pictures that are cut off count as `stop`.

Write what you find into the list `read` in findings.json, in the same form:

```json
{"level": "stop", "title": "The same course costs the same everywhere", "answer": "No",
 "why": "First Strokes costs 65 on the first page and 75 on the prices page.",
 "fix": "Ask the owner which one is right.",
 "where": ["https://example.com/: 65", "https://example.com/prices/: 75"]}
```

Write the title as the thing that should be true, so that the answer can be Yes or No. Quote the exact words or numbers in `where`: the owner has to find the place without you.

## 3. Think before you hand it over

The script goes by rules, and rules have exceptions. Go through every `stop` and `soon` and ask if it matters for this site:

- On a test address it is right that Google stays away. The script says so. Then the point to check is the plan for the day of the move.
- A page can be hidden from Google on purpose, for example a thank-you page or a basket.
- An answer like 403, 429 or 999 from another website is not a dead link: big sites such as LinkedIn turn checks away. The script leaves those out, and server errors of other websites too; do not add them.
- The same page under many addresses with a question mark, like a shop list sorted in five ways, counts once.
- Links that do something when they are opened, like "add to basket" or "log out", are never opened. Try those by hand.

Change a level in findings.json if you have a reason, and add the reason to `why`. Never lower one to make the page look better.

## 4. Make the page

```bash
python3 scripts/report.py findings.json --out launch-checklist.html
```

Look at it once. Then give it to the person with two or three sentences: ready or not, the one or two things that matter most, and what they have to try themselves. The page has the rest, so do not repeat it.

## 5. After the fixes

If you are asked to fix things, read `references/where-to-fix.md` for the place in WordPress, Shopify, Squarespace, Wix and Webflow. Make a backup first, change one thing at a time, and ask before you change words, prices or anything else that the owner has to decide.

Then check again and let the script compare:

```bash
python3 scripts/check.py https://example.com --before findings.json --out second.json
```

Read the places from your own list again too. What is right now goes into `read` as `{"level": "fine", "title": "...", "fixed": true}`. The new page marks everything that was fixed with a bar in the margin.
