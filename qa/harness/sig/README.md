# Driving the real directions field

The space bar was reported broken four times and rewritten three times, and
every fix was in the right place for the wrong fault. Reading the source found
nothing, twice, because nothing was wrong with the key: `expandLocal` ran on
BLUR and collapsed every run of spaces, so everything a dispenser typed
survived until they looked away.

It was found in ten minutes by typing into the real component in a browser.

    # 1. bundle the component with a harness around it
    cd frontend
    cp ../qa/harness/sig/main.tsx src/__sigharness.tsx
    npx esbuild src/__sigharness.tsx --bundle --format=esm --jsx=automatic \
      --outfile=../qa/harness/sig/main.js \
      --define:process.env.NODE_ENV='"development"' \
      --define:import.meta.env='{"MODE":"development","DEV":true,"PROD":false,"BASE_URL":"/"}'
    rm src/__sigharness.tsx          # it must never reach a build

    # 2. serve it (file:// is blocked by CORS for modules)
    cd ../qa/harness/sig && python -m http.server 5199 --bind 127.0.0.1 &

    # 3. type into it
    node ~/.claude/skills/browser-automation/browser.mjs \
      http://127.0.0.1:5199/index.html --script ./drive.mjs

`drive.mjs` serves the book to the component's own fetch, then presses real
keys and reports what the field holds after each case - including after blur,
which is where the fault was.

TWO THINGS THAT COST TIME, written down so they do not cost it again:

  * `import.meta.env` is Vite's and esbuild leaves it alone, so the bundle
    throws on load and React never mounts. The page comes up blank with no
    error in the report. Define it.
  * A module cannot be loaded over `file://`. It is a CORS error that looks
    like a missing file.
