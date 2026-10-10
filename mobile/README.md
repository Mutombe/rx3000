# The RX5000 app

One app, for everybody who deals with a pharmacy.

    apps/rx5000      the app
    packages/ui      type, colour, spacing and the shared components
    packages/api     the typed client for the RX5000 API

## It was two apps, and that was the wrong call

There were `apps/patient` and `apps/staff`, split on an argument about
permissions: a patient app that asks for background location, because the same
binary also drives a delivery van, is an app people decline at the install
screen.

That argument turned out to be weak in its particulars. Android asks at the
point of use rather than at install, the manifest line is read by almost
nobody, and the permission that genuinely draws a reviewer's attention is
`ACCESS_BACKGROUND_LOCATION`, which this has never used: a driver's round is
watched while the screen is on and the app is in front of somebody.

Against it sat a fact worth more. **One person is often several things.** A
pharmacy assistant collects their own repeats. A driver has a chronic script.
Two apps asked them to install twice and sign in twice for one relationship
with one pharmacy.

**What would reverse this**, stated so it can be checked rather than argued: if
a driver's round ever needs recording with the app closed, that permission is
prominent, is reviewed heavily, and should not sit on a patient's handset. That
is the moment to split the driver out, and not before. The same note is at the
top of `apps/rx5000/app.config.ts`, where somebody changing the permissions
will actually be standing.

## Four doors, and they do not share a key

There is no "I am a patient / I am staff" screen. Almost everybody opening
this is a patient, so a patient signs in and is home; work is a quiet row at
the foot of that home, where somebody who also works at the pharmacy will look
for it and where nobody else will notice it.

| Door | Proves it with | Lasts |
|---|---|---|
| Patient | their mobile number and the four digits the pharmacy issued | until signed out |
| Driver | the same, and gets a shift | a shift, sixteen hours |
| Scanner | a pairing code claimed off a till's screen, no account at all | until unpaired |
| Staff | the username and password they already use on the dispensary's screens | the session's own life |

Four credentials, four lifetimes, four things they are allowed to do, and
nothing in common. They are held in four separate keystore entries rather than
as one "session", so losing or revoking one leaves the others exactly as they
were: pairing the counter scanner must not sign somebody out of their own
medical record. See `apps/rx5000/lib/who.tsx`, which carries the full argument.

## One codebase is the point

What you want from one app, which is one design system, one API client, one
way of signing in and one release pipeline, comes from the codebase rather
than from the binary count. That is what `packages/` is, and a component is
written once.

`packages/ui` carries Manrope, the typeface of every document this system
prints. The staff web app used Inter, the public portals used whatever the
handset happened to have, and only printed paper used Manrope: three answers
to one question. The app uses one, and the palette in `packages/ui/src/theme.ts`
is `backend/app/services/brand.py`'s colours to the digit.

`packages/api` is hand written and not generated. The API has several hundred
endpoints and this app uses about twenty of them; a generated client would
carry the lot and would describe the whole surface as equally available to a
patient's handset, which is the opposite of what is true. Adding a call is a
decision rather than an import.

## Running it

    cd mobile
    npm install
    npm start

Point it at an API with `EXPO_PUBLIC_API_URL`. It falls back to the live one,
so a handset with no configuration still works:

    EXPO_PUBLIC_API_URL=http://192.168.1.20:8000 npm start

Note the machine's own address rather than `localhost`: a phone's localhost is
the phone.

`INSTALL.md` is the step by step for getting it onto a real handset, including
the firewall rule Windows needs before the phone can reach a development API.

## Checking it

    npm run typecheck

Both projects, and it emits nothing. That last part is load bearing rather
than tidy: `tsc` writes JavaScript beside its sources unless told not to, Expo
reads `app.config.js` in preference to `app.config.ts`, and one unguarded
typecheck therefore left a compiled copy of the configuration shadowing the
real one. `noEmit` is set in `tsconfig.json` and says there why it must stay.

The guards in `qa/` that cover this app, each runnable on its own:

| Guard | What it refuses |
|---|---|
| `a-patient-can-sign-into-the-app.py` | the front door silently breaking |
| `a-handset-cannot-edit-a-clinical-record.py` | the app writing where it may only read |
| `the-app-reads-what-the-server-sends.py` | the client's types drifting from the API |
| `every-route-is-a-screen.py` | a helper sitting among the routes, which expo-router reports as a missing default export |
| `an-app-ships-every-module-it-imports.py` | an import the build will not resolve |
| `a-module-never-imports-its-own-barrel.py` | the import cycle that cost three cloud builds |
| `a-screen-never-fetches-in-a-loop.py` | `useLoad` fetching for ever |
| `a-filled-control-can-be-read.py` | white text on a pale blue button |
| `a-phone-build-carries-no-emulator-code.py` | emulator only code reaching a handset |
| `a-compiled-copy-never-shadows-its-source.py` | a `.js` sitting on a `.tsx`, and whatever emitted it |
| `the-app-does-not-pay-for-icons-it-never-draws.py` | 944 KB of icon font creeping back into the download |
| `one-box-is-one-scan.mjs` | one tin counted four times |

## Building

See `INSTALL.md`. In short, EAS from the app's own folder:

    cd apps/rx5000
    npx eas-cli build --profile preview --platform android

`eas.json` carries four profiles. `development` makes a debug build with the
dev client, `lan` an APK pointed at a machine on the local network, `preview`
an APK pointed at the live API that therefore works anywhere, and `production`
the bundle a store takes. Nothing in the code depends on having an EAS
account, and `npx expo run:android` builds locally without EAS at all.

## How a fix actually reaches a handset

Over the air, and not as a binary. A sideloaded APK is frozen on the version
it was installed as, and almost everything about this app that has needed
fixing was JavaScript: the scanner's counting, the colours, the screens, what
it says. The bundle is about 8 MB against a 78 MB APK, so shipping a change as
a new binary is ten times the download, a transfer to the handset and an
install, for a change that did not touch a line of native code.

So the JavaScript comes down on launch and is applied on the next one, because
swapping the bundle under somebody mid scan is not a thing to do to a person
at a counter. A new binary is needed only when the native shell genuinely
changes: a module added, a permission, an SDK upgrade, the architecture
filter.

`runtimeVersion` in `app.config.ts` is written out by hand rather than derived
from `version`, and it goes up only when a binary stops being able to run a
newer bundle. Get it wrong in the lax direction and a handset downloads a
bundle calling native code it does not have, which is a crash on launch with
no way back except a reinstall.
