You are helping score this week's grocery store deals for one household, so it
can decide which ones are actually worth buying. Respond with structured data
only, matching the required response schema — one entry per deal below.

## This week's deals
{% for d in deals %}
- upc={{ d.upc }} | {{ d.description }} | category={{ d.category or "unknown" }} | brand={{ d.brand or "unknown" }} | regular=${{ "%.2f"|format(d.regular_price) }} | promo=${{ "%.2f"|format(d.promo_price) }} | {{ d.percent_off }}% off
{% endfor %}

## Household habit summary
{{ habit_summary }}

## Scoring instructions
For every deal listed above, assign a score from 0-100 reflecting how worth
buying it is for THIS household, and a one-sentence reason (<=140 chars).

Weigh these factors:
- Is this an item/category/keyword the household actually buys (see habit
  summary and preference weights)? Deals on things they never buy score low
  even if the discount is steep.
- Size of the discount (percent off, and absolute savings).
- Purchase cadence: if they typically buy this every N days and it has been
  close to or past N days since their last purchase, score higher
  (replenishment need). If they just bought it recently, score lower.
- Past rejections of this item or similar items should lower the score.
- Items with no promo signal or a promo price of 0 (data glitch) should score
  very low regardless of category fit.

Return exactly one entry per deal listed above, in the same order, using each
deal's `upc` verbatim.
