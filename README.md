# Website launch check

A Claude skill that looks at a website before it goes live and writes one page for the owner: what has to be fixed first, what can wait a week, and what a person has to try by hand.

**[Try it on a sample website](https://vaibhav-kumar-dev.github.io/website-launch-check/)**: plant a mistake with a switch, press the button and see if the check finds it. The skill's own script runs in your browser.

![The checklist card next to a sample website and a panel of switches](docs/page.jpg)

## Why

Launches go wrong on small things: the setting that hides the site from Google, a link back to the test site, a photo of 8 MB, two prices for the same course. Most of that a script finds in seconds. The rest only somebody finds who reads the pages, and that is Claude's part.

The page looks like the checklist card in a cockpit, for the same reason. It is short, every line has one answer, and nobody has to remember anything.

## Put it into Claude

**Claude app:** download [website-launch-check.skill](https://vaibhav-kumar-dev.github.io/website-launch-check/website-launch-check.skill) and add it under Skills in the settings.

**Claude Code:**

```bash
git clone https://github.com/vaibhav-kumar-dev/website-launch-check
cp -r website-launch-check/skill/website-launch-check ~/.claude/skills/
```

Then ask in your own words: "We go live tomorrow. Is https://your-website.com ready?"

**Without Claude** the script works too. It needs Python 3.9 or newer and nothing else:

```bash
cd skill/website-launch-check
python3 scripts/check.py https://your-website.com
python3 scripts/report.py findings.json
```

## What it looks at

| Part | Points |
| --- | --- |
| Address | https, old http addresses, www, certificate, wrong addresses |
| Google | hidden pages, robots.txt, sitemap, canonical addresses, titles, descriptions, headlines |
| Words | placeholder text, sample posts, made-up phone numbers, the year at the bottom |
| Links | dead links and pictures, links to the test site, links that go nowhere |
| Phone and speed | pages that do not fit, heavy pictures, slow answers |
| People | picture descriptions, button names, form labels, language, privacy page |
| Numbers | visit counter missing, on some pages only, or an old one that stopped counting |
| Safety | parts without https, private files that anybody can open |
| Read by Claude | prices, dates and promises that do not agree, buttons that say something else than they do |

## What it does not do

- It only reads. It never sends a form, never logs in and changes nothing. Links that do something, like "add to basket" or "log out", it does not open at all. There are tests for that.
- It opens at most 60 pages, or as many as you say with `--max`.
- It does not see what only JavaScript puts on a page. It says so when a page looks empty.
- It is no legal check and no full accessibility check.

Use it on websites that are yours, or that you were asked to check.

## How it is tested

The sample website has twelve mistakes that can be planted ([`demo-site/mistakes.json`](demo-site/mistakes.json)). The tests plant each one alone and all together. Each time the check has to find exactly those and nothing else. The finished site has to pass. The same script also runs against a real server, on Windows, macOS and Linux.

A second set of tests has what real websites throw at a check: addresses with spaces and umlauts, LinkedIn answering 999, an address typed without www, one page under many `?query` addresses, icons that carry a title, counting pixels, visit counters that are not Google's, a firewall that turns the check away, and 300 pages of random garbage.

```bash
python3 -m unittest discover -s test
```

## Where things are

```
skill/website-launch-check/   the skill: SKILL.md, two scripts, a guide for fixing, the look of the card
demo-site/                    the sample website and the mistakes
site/                         the live page
test/
```

Typeface: B612, made for cockpit screens, under the SIL Open Font License.

Built by Vaibhav Kumar. MIT License.
