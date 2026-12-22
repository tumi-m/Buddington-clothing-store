# LOOKDEV: "The wearer stands still"

Working brief for the v2 visual rebuild. Written before production code; the
build is judged against this file, in rendered pixels, never in code.

## The idea

Home says it in photographs: the city rushes, one man does not move. The
Experience page now says the same thing in three dimensions: **a garment stands
in an open field, worn by nobody. The weather moves. The garment holds.** The
invisible wearer is also what GHOST has always been about (a silhouette the
machine cannot read), so one idea carries all three rooms.

Place: a *vlei* (shallow wetland lake) below Table Mountain. Cape Town keeps
hippos in one (Rondevlei, reintroduced 1981), and Nguni cattle are the
indigenous herd, so the hippos and cattle the owner asked for belong here rather
than being dropped in. The fan is a film-set wind machine: this is a location
shoot, and the crew has just stepped out of frame.

## References studied

- Ghost-mannequin and CLO3D apparel imagery: the neck cavity is what sells it
  (you must see *into* the garment, with a shadow just inside the neckline).
- Table Mountain across water from the north: Devil's Peak on the left, a flat
  3 km summit at 1,087 m, Lion's Head at 669 m standing apart on the right.
  Hard horizontal sandstone cliff bands over softer, concave lower slopes.
- Ghost of Tsushima grass (GDC 2021): Voronoi clumping, because even random
  blades read as a golf course; wind as scrolling noise with gusts you can see
  cross the field.
- Hippos at rest show ears, eyes, nostrils and a back. The rest is underwater.
- Film wind machines: a deep drum, a wire guard, a yoke, a heavy wheeled stand.

## Focal hierarchy

1. The garment: brightest or darkest shape in frame, sharpest edge, the only
   thing at full contrast. Centre, chest height, about 60% of frame height.
2. The wind machine: right third and whole, so nobody has to ask what is blowing.
   On a tall screen it stands behind the garment's shoulder instead.
3. The mountain: a flat horizontal behind a vertical garment, in haze.
Everything else (reeds, water, cattle, hippos) is found, not presented.

## Light and value

- Default: low sun after a cleared front, from camera left. What is seen of the sky
  puts it behind the garment, so grass is translucent; what casts the shadows stands
  a little in front, so that they fall where the camera can see where they start. Fill is the sky, cool. Ratio about 4:1.
- Atmosphere does the depth: near ground carries full contrast, the far shore
  half, the mountain a third. Nothing in the distance may be as dark as the
  garment's own shadow.
- Weather is a change of light first and particles second.
- Night is lit by a lamp you can see. No light without a source. A wet night has a second:
  low cloud over a city glows, so rain and hail are less dark than a clear sky.
- The cloth is part white-balanced under a warm sun: obsidian must not sell as brown.
- Palette: cold grass, slate water, bone sky, one cobalt accent in the UI only.

## Material truth

- Cloth has thickness, a lining, weave at arm's length, sheen at grazing angles,
  and folds that start at a cause (a seam, an elbow, a pocket, the wind).
- Grass varies in height, hue, lean and density by clump. Tips are lighter.
- Water reflects the actual sky and mountain, breaks up near the bank, and darkens
  looking down.
- Nobody is in the clothes, but somebody casts the shadow: head, legs and all. It is
  what says the garment is worn and not hung.
- Ground contact everywhere: the garment casts a real shadow, legs sit in grass,
  and lying snow takes in whatever stands in it.
- Standing water is still and broad with a few rings on it. Fine sparkle is frost.
- Rain and snow cloud comes down over the summit. No outline is ruled on the sky.
- Under rain cloud a silk lights the garment. A black jacket is not a hole.
- A turned edge shows its outer cloth. Lining is seen only by looking into the piece.
- A hem on a cord stays gathered to the wearer; a cut hem goes where the wind goes.
  A sleeve has an arm in it and a trouser leg has a leg in it, at any wind.

## Motion

- Cloth: heavy pieces swing late and settle late; light ones snap at the hem.
  A heavy cloth resists a whole curve, not only a crease: it never folds like card.
  Pressed flat on the windward side, open on the lee. Never rubbery. A sleeve has an
  arm in it, and one front stays over the other until the wind parts them.
- Gusts arrive as an event: you see them cross the grass, then the garment moves.
- Camera: one long glide, no reversals, settles rather than stops.
- UI: 120 to 260 ms, ease-out, transform and opacity. Type width is the site's
  wind gauge: Archivo's width axis opens as wind rises and on hover.

## Five giveaways of amateur work, and the counter

1. **Primitives as nature** (sphere trees, capsule animals). Counter: sculpted
   or simulated geometry only; what cannot be made convincing near is moved
   into haze or cut.
2. **An edge to the world.** Counter: ground fades into fog before it ends; a
   painted far range wraps the horizon.
3. **A photo on a plane pretending to be clothing.** Counter: real garment
   geometry, sewn and draped on a body, simulated in the browser.
4. **Weather as a switch.** Counter: every light, fog, sky and surface value is
   interpolated; particles fade in; wet surfaces get wet.
5. **UI laid over a scene.** Counter: controls live in one instrument strip with
   its own ground; nothing floats on the picture without a reason.

## The rest of the site

Home has a voice; Collection, Product, Ghost and the bag did not. One system:

- **One family.** Archivo everywhere, using its width axis (62% to 125%) for
  hierarchy instead of a second typeface. JetBrains Mono for codes only.
- **Square.** No radius anywhere. No cards, no shadows, no pills, no tinted
  icon squares, no breadcrumb counters. Hairlines and full-bleed images.
- **Hard grounds.** White, ink, cobalt. Sections change on an edge.
- **Garments are the pictures.** Every piece is shown as the thing it is named,
  as a rendered digital sample from the same geometry used in the field, with
  its own back, side and macro beside it. Campaign photographs stay on Home, where
  a line says that what they show is not for sale. Labelled as digital samples.
- **The trial.** Each piece can be held at gale for six seconds. It is ticked on the
  rail when it has been, and only then. Gale is the Beaufort word and means it: air
  passes the garment at 17.2 m/s or more, on average, once the machine is at the mark.
