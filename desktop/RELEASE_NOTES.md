# What is new

## The register cards line up

The medicine's name was **centred** while the line of facts beneath it was
left-aligned — so every name began wherever its own length left it, and no
two cards in the grid agreed on where anything started.

The stylesheet said `text-align: left`. The cause was that the name sits
inside a button, and every button in this product is a flex row that
centres what it holds — which `text-align` has no effect on at all. It
read as left-aligned in the code and was centred on the screen.

Now the name and the facts under it begin at the same place on every card,
and every card is the same height.

> Measured rather than eyeballed: the page is rendered in a browser and the
> two left edges compared on each card, so this cannot quietly come back.
