# Where to fix it

The words in menus change. If a name here does not match what you see, look for the closest one and say what you clicked.

## WordPress

| Point | Where |
|---|---|
| Google may show the site | Settings, Reading, "Discourage search engines from indexing this site". Look into the SEO plugin too: single pages can be set to noindex there. |
| Old http addresses, two site addresses | Settings, General: both addresses with https. Then the redirect at the host. |
| Links to the test site | Search and replace in the database, with the host's tool, WP-CLI (`wp search-replace 'https://staging.example.com' 'https://example.com' --dry-run` first) or a plugin. Never with plain SQL: it breaks saved settings that count their letters. With Elementor, also Elementor, Tools, Replace URL. |
| Titles, descriptions, sharing picture, canonical address | The SEO plugin (Yoast, Rank Math, SEOPress), on each page. |
| Sitemap | `/wp-sitemap.xml` comes with WordPress and goes away while the site is hidden from Google. SEO plugins make their own. |
| Icon in the tab | Settings, General, Site Icon. |
| Alternative texts | Media library. The text there is only used when a picture is inserted again: for pictures that are already on a page, change it in the page. |
| Sample post and sample page | Posts, "Hello world!", and Pages, "Sample Page": delete both. |
| Year at the bottom | Footer in the theme or the page builder. Many builders have a current-date field. |
| Page answers slowly | Page caching at the host first, a caching plugin second. |

## Shopify

| Point | Where |
|---|---|
| Google may show the site | Online Store, Preferences: take the password off. |
| Title and description of the first page, sharing picture | Online Store, Preferences. |
| Titles and descriptions of other pages | At the bottom of each product, collection and page. |
| Redirects for old addresses | Content, Menus or Online Store, Navigation: URL redirects. |
| Icon in the tab, year, footer | The theme editor. |

## Squarespace, Wix, Webflow

| Point | Squarespace | Wix | Webflow |
|---|---|---|---|
| Google may show the site | Site availability must be public, then the SEO settings | SEO settings: let search engines index the site | Site settings, SEO: the webflow.io address stays hidden, the real domain must not be |
| Titles and descriptions | Page settings, SEO | Page settings, SEO basics | Page settings |
| Icon in the tab | Browser icon in the design settings | Site settings, favicon | Site settings, General |
| Redirects | URL mappings | URL redirect manager | Site settings, Publishing |

## At the host, for every kind of site

- **https and www**: one redirect rule each, both to the same final address. Check that `http://`, `http://www.` and `https://www.` all end there.
- **Private files**: delete them, do not only block them. If a file held a password or a key, change that password or key at once: somebody may have read it already. Tell the owner in plain words.
- **Mail from forms**: many hosts send form mail that lands in spam. If the test mail does not arrive, send the mail through the owner's mail provider (SMTP) and check SPF and DKIM of the domain.
- **Certificate**: most hosts renew it by themselves. If it ends within three weeks, ask the host why.
