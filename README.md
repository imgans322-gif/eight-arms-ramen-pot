# Eight Arms, One Ramen Pot

[![make.fun · u-bryanphan-eight-arms-one-ramen-pot-918097a0](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0.svg)](https://make.fun/bounty/u-bryanphan-eight-arms-one-ramen-pot-918097a0?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-eight-arms-one-ramen-pot-918097a0)
[![rank](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0/imgans322-gif/eight-arms-ramen-pot/rank.svg)](https://make.fun/bounty/u-bryanphan-eight-arms-one-ramen-pot-918097a0/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-eight-arms-one-ramen-pot-918097a0)
[![reward](https://make.fun/badge/u-bryanphan-eight-arms-one-ramen-pot-918097a0/imgans322-gif/eight-arms-ramen-pot/reward.svg)](https://make.fun/bounty/u-bryanphan-eight-arms-one-ramen-pot-918097a0?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-eight-arms-one-ramen-pot-918097a0)

A focused octopus chef in a hachimaki headband runs a busy ramen counter
with all eight arms at once: stirring the big pot, lifting a tall arc of
noodles, flipping gyoza, serving a finished bowl, sprinkling spring
onions, ringing the service bell, checking an order ticket — and keeping
a tiny coffee going for itself. Three happy customers (a cat, a kid and a
salaryman) wait at the counter under warm lantern light.

Pure Python standard library: a small custom rasterizer draws the scene
at 2x supersampling and downscales it to a 1024x1024 PNG. No image
libraries, deterministic output.

## Run

```sh
python3 -P -s main.py
```

Writes `/output/entry.png` when `/output` exists and is writable,
otherwise `./entry.png` beside the current directory.
