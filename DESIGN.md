# Design

The look of invoice-reader-ak.vercel.app. Values live in `site/style.css`; this file says when to use them.
Chosen 2 January 2027: **exact, inky, bill book**. In a carbon-copy bill book each copy has its own color, and the color of
the copy says where it goes. The site uses the same rule.

## Color

| Token | Means | Use |
|---|---|---|
| `--white` | approved | the white copy |
| `--canary` | goes to a person | the yellow copy, and the section on what the reader can't do |
| `--pink`, `--red` | a mistake | the pink copy, a sum that does not agree |
| `--carbon`, `--deep` | carbon paper | the desk behind the copies, the footer |
| `--blue` | the reader's pen | boxes on the page, ticks, focus, button hover |
| `--pale` | quiet paper | the results section, the "This reader" column |

The three copy colors never decorate. If something is yellow, a person should look at it. Words always say the same thing.

## Type

One family, Anek Latin (Ek Type, Mumbai). Headings are 720 to 750 weight and 85 to 90% width; text is normal width.
Figures are tabular, so columns of numbers line up. Smallest size is .9rem.

## Parts

- **Slip:** one small rectangle is one test page. Used for all 308 pages at the top and for each set in the results.
- **The bill:** what the reader read, laid out like a bill. Each check is written next to the lines it is about. The
  whole sheet takes the color of its copy, and changes when a number is edited.
- **Steps:** one real test invoice followed through all four steps, never a drawing of one.

## Rules

- Corners are 0 to 2px. No shadows, except under the result when it stays on screen on a phone.
- On phones the result comes before the photo, and the examples are one strip that scrolls sideways.
- Motion: the slips are dealt once on load, and the sheet fades to its new color. Both stop for reduced motion.
- Checks before publishing: `scripts/check_layout.cjs` at 11 sizes, axe with 0 violations.

`scripts/check_layout.cjs --og` retakes the link preview picture (`site/og.png`). The design before this one is at the
git tag `before-makeover`.
