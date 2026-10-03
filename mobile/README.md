# The RX5000 apps

Two apps, one codebase.

| | `apps/patient` | `apps/staff` |
|---|---|---|
| Called | RX5000 | RX5000 Staff |
| For | patients | the till, the scanner, drivers, head office |
| Store | public Play Store listing | internal track |
| Asks for | notifications | camera, location |

## Why two apps and not one

It is tempting to ship one binary and show different screens to different
people, and it is the wrong call for two reasons that have nothing to do with
tidiness.

**Permissions.** A patient app that asks for background location, because the
same binary also drives a delivery van, is an app people decline at the
install screen. Google review will also ask why a pharmacy's patient app
needs it, and the honest answer is that it does not.

**The listing.** A store page is written for one audience. A patient opening
"RX5000" and finding a Till does not think "how versatile", they think they
have the wrong app.

What you actually want from one app, which is one design system, one API
client, one way of signing in and one release pipeline, comes from the
CODEBASE. That is what `packages/` is. A component is written once.

## Layout

    apps/patient      the patient app
    apps/staff        the staff app
    packages/ui       type, colour, spacing and the shared components
    packages/api      the typed client for the RX5000 API

`packages/ui` carries Manrope, which is the typeface of every document this
system prints. Until now the staff web app used Inter, the public portals used
whatever the phone had, and only printed paper used Manrope: three strategies
for one product. The apps use one.

## Running it

    cd mobile
    npm install
    npm run patient        # or: npm run staff

Point it at an API with `EXPO_PUBLIC_API_URL`. It falls back to the live one,
so a phone with no `.env` still works:

    EXPO_PUBLIC_API_URL=http://192.168.1.20:8000 npm run patient

Note the IP rather than `localhost`: a phone's localhost is the phone.

## Building

EAS, when there is an account to build on:

    npx eas build --platform android --profile preview

`eas.json` carries three profiles. `development` makes a debug build with the
dev client, `preview` an APK you can hand somebody, `production` the bundle a
store takes. Nothing here needs an account until the moment you run a build,
so none of the code depends on having one, and `npx expo run:android` builds
locally without EAS at all.
