# Explicit offer campaign excludes Oliz

**Status: accepted**

## Context

When a campaign was explicitly selected for an offer line, basket resolution
still compared that campaign with the product's Oliz price. If Oliz offered a
larger discount, the line was priced as Oliz and generated Oliz share even
though the employee had selected the campaign. This also differed from the
campaign preview and editor behavior: the preview excluded Oliz, but the
editor replaced a selected campaign preview with the lower Oliz price and
recalculated the sale price from it.

Production offers 11 and 13 exposed a second case. A campaign can have qualifying
products (the trigger) and benefit products. The benefit line used the
campaign, but a qualifying line in the same basket still used its Oliz price and
generated Oliz share. The campaign discount and Oliz were thus paid in the same
basket decision. The explicit-selection fix alone did not cover automatic
qualifying lines.

## Decision

An explicitly selected campaign is the company discount source for that line
when the campaign applies. Oliz is not a competing candidate for that line.
Other lines resolve independently: automatic selections may still choose the
best campaign or Oliz benefit, and a line with no campaign selection may still
use Oliz.

Only one company discount source applies to a line. Campaign and Oliz benefits
are never added together.

A campaign with qualifying products is resolved as one group:

- Benefit and qualifying lines that participate in the campaign are considered
  together.
- If the campaign is used on its benefit lines, every participating qualifying
  line uses the campaign source at regular price with no Oliz price or Oliz
  share.
- The group chooses the option with the larger total discount: the campaign
  benefit total versus the total of the participants' best non-campaign
  alternatives (for example Oliz or another campaign).
- An explicitly selected campaign forces its group. One-time basket campaigns
  keep their existing pro-rata allocation and trigger selection behavior.

## Consequences

- Explicit campaign lines carry campaign pricing and campaign share snapshots.
- Explicit campaign lines do not produce Oliz share.
- Qualifying lines in an applied campaign group do not produce Oliz share.
- If the group's Oliz alternatives are larger, the campaign is not applied to
  that group and all participants keep their best alternatives.
- The offer editor keeps the selected campaign's price when the selection
  changes; it does not substitute the Oliz preview.
- Automatic and no-campaign line resolution keeps its existing comparison
  behavior.
- Existing offer snapshots remain immutable; this decision affects newly
  prepared offers.
