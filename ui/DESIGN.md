# Scriba UI design

No brand exists for Scriba, so the UI uses a neutral baseline. Change the tokens in `app/globals.css`, not the components.

- **Mood:** a quiet work tool. The page image and the numbers carry the attention; the chrome stays out of the way.
- **Layout:** fixed left sidebar (navigation, sign-out), content up to 1400 px. Review screen: page image left (sticky), fields right.
- **Density:** compact. 14 px body, 32 px controls, tables with 7 px cell padding. Numbers use tabular figures.
- **Shape:** 6 px radius on panels, 4 px on controls, one light shadow (login card only). Borders, not shadows, separate panels.
- **Colour:** off-white background, white surfaces, one blue accent for actions and focus. Confidence colours are fixed meanings everywhere: green high, amber medium, red low. The same three colours mark document status (done, waiting, failed).
- **Type:** the system font stack; system monospace for traces and codes.
- **Icons:** Lucide React, 16 px, stroke 1.75, `currentColor`. Icon-only buttons carry an `aria-label`.
- **Motion:** only a 120 ms background change and a small press scale on buttons; none when reduced motion is requested.
- **Don't:** gradients, emoji, decorative illustrations, animated loaders beyond text ("Uploading…").
