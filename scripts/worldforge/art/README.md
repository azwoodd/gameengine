# Expedition UI source art

Original PNGs generated with the built-in OpenAI Image Generation tool for this project on 12 December 2026. No resizing or cropping has been applied. Both files decoded fully in the local Python environment. They are source art for the next visual pass. The launcher uses both originals. The runtime build copies the item atlas next to the executable and verifies its hash before decoding it.

## [items.png](items.png)

1254 × 1254, RGBA, SHA-256 `4ea8c257c2a556c7d28ea6816e53f3d4c3d5aa4e66e852f1cb727c63f0853685`. Use normalised UV quarters. Rounding a fixed integer cell size repeatedly will drift. Zero pixels with alpha greater than 128 crossed the three internal test lines in either direction at floor(k × 1254 / 4). Check bilinear bleed at actual HUD sizes before shipping.

| Index | Left | Middle left | Middle right | Right |
| --- | --- | --- | --- | --- |
| 0–3 | Glove / empty hands | Wooden mallet | Log | Berries |
| 4–7 | Bandage | Lantern | Flask | Planks |
| 8–11 | Compass | Backpack | Shelter | Spruce |
| 12–15 | Health | Hunger | Thirst | Energy |

These are illustration IDs. Gameplay inventory IDs, hotbar positions and quantities are independent. Empty slots must never create items.

### Generation prompt

> A single production inventory icon sprite atlas for an original grounded medieval wilderness survival game, square PNG, transparent background. Absolutely precise 4 columns by 4 rows equal 16 cells, no visible grid lines, no text, numbers, plates, borders, frames or backdrop. One fully isolated opaque item in the middle of each equal cell. Each item fills just 72% of its own cell, wide clear transparent padding on all four sides. Each row is exactly one quarter of the sheet high. Beautiful believable three-quarter miniature object illustrations, rich aged natural colours, dramatic crisp warm upper-left highlights and detailed hand-painted materials, readable at 48 pixels on a dark interface. Row one left to right: a brown leather glove clenched in fist shape, a carpenter's wooden mallet laid diagonally, a single short rough oak log showing cut end, a small cluster of wild ruby red berries with green leaves. Row two: one roll of cream linen bandage with a terracotta stripe, an antique brass camping lantern glowing amber, a stoppered blue water flask wrapped in leather, a stack of four rough-sawn golden wooden planks tied in cord. Row three: open brass pocket compass, traveller's cognac leather backpack, little rustic timber cabin with pitched roof, a single spruce tree. Row four: a red ruby heart icon, a browned roast chicken leg, a sparkling blue water droplet, a bold golden lightning bolt. Just the 16 isolated evenly spaced icons. No overlap between cells.

## [dawn.png](dawn.png)

1672 × 941, RGB, SHA-256 `b91a474388869335fbffea1c068d6a10d10d855f45c139686c6a52534b3b3da1`. Backdrop for spawn selection. Preserve the horizon on resize. This is an illustration. Only show a local terrain preview when real data exists for the pin.

### Generation prompt

> Generate one wide 16:9 cinematic background painting for a grounded wilderness game's location selection screen. No user interface, no lettering, no insignia, no planet, no floating globe, no people, no structures, no roads. A very low horizon: the bottom 26 percent of the frame shows a luminous still mountain lake reflecting the dawn, distant blue serrated alpine summits with lingering snow, rows of backlit evergreen forest, layered blue mist pooled between valleys, dark tumbling foreground rocks and sharp black pine silhouettes framing the lower far left and far right. A warm band of bronze and peach sunrise peeking at the horizon one third from the left with sunbeams kissing the mist. A vast, deep ink navy pre-dawn sky with scattered pin-prick white stars and a subtle diagonal dusty Milky Way fills the top 74 percent of the frame, no bright distractions in the center or at the sides. Contrasting amber edges, high dynamic range, grounded and believable realistic concept art, rich details and quiet atmosphere. The central area should be clean and dark to put a globe on it later.
