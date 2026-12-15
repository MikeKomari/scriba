# Scriba UI design

The choices this UI is built on. Change the tokens in `app/globals.css`, not the components.

- **Mood:** "Ledger". A finance clerk's desk: warm paper, ink, ruled lines. Calm and trustworthy; the page image and the figures carry the attention.
- **References:** Ramp and Mercury (quiet finance tools), the Rossum review screen (document beside fields).
- **Layout:** fixed left sidebar on a darker paper tone (brand, navigation, sign-out); content up to 1400 px. Page titles sit on a heavy ink rule. Review screen: page image left (sticky, lifted like a sheet), fields right as one ruled ledger card with a sticky action bar.
- **Signature:** fields that need attention are tinted ochre (medium) or red ink (low) with a left rule; failing checks get a slightly rotated "FAIL" stamp; matches on the page are marked like a highlighter.
- **Density:** 14 px body, 34 px controls, 9 px table cell padding.
- **Shape:** 4 px radius on panels, 3 px on controls. Borders separate panels; one soft shadow on cards (KPIs, review fields, login, page image).
- **Colour:** paper `#f4efe4`, sheet `#fffcf5`, ink `#1d1a15`, one ink-green accent `#1f4d3a` for actions and focus. Confidence colours keep fixed meanings everywhere: green high, ochre medium, red ink low. The same three mark document status (done, waiting, failed).
- **Type:** Fraunces (serif) for headings and empty states; IBM Plex Sans for body; IBM Plex Mono for every figure, label, status and trace. All self-hosted via fontsource.
- **Icons:** Lucide React, 16 px, stroke 1.75, `currentColor`. Icon-only buttons carry an `aria-label`.
- **Motion:** 140 ms colour changes, a 1 px press on buttons, a short fade-in on page highlights; none when reduced motion is requested.
- **Don't:** gradients, emoji, decorative illustrations, animated loaders beyond text ("Uploading…").
