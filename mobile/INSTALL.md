# Getting it onto a phone

Three ways, in order of how long they take.

1. **Expo Go**, about two minutes, no account, and it reloads as you edit.
2. **A `preview` APK**, fifteen minutes, points at the live API, so it works
   anywhere on mobile data and you can send it to anybody.
3. **A `lan` APK**, same build time, points at the development API on this
   machine. Only worth it when you need a real binary against local data.

There is one app now, at `mobile/apps/rx5000`. It used to be two, `patient`
and `staff`, and every instruction below used to say which one to run from.
See `README.md` for why that changed.

---

## 1. Right now, with Expo Go

Install **Expo Go** from the Play Store, then on this machine:

    cd mobile
    npm install
    npm start

A QR code appears in the terminal. Scan it with Expo Go and the app opens.
Edit a file and it reloads on the phone while you are holding it, which is
what makes this the one to develop against.

Expo Go works out this machine's address every time it starts, so none of the
firewall and IP business below applies to it unless you are pointing it at the
development API. For that, see **The development API** at the foot of this
file.

**What does not work in Expo Go:** push notifications. Android stopped
allowing remote push inside Expo Go, so adding a pharmacy says notifications
are unavailable rather than asking permission. Everything else behaves:
signing in, the texted code, finding your pharmacy, your record, the driver's
round, the map and the scanner.

---

## 2. A real APK you can install and keep

Built in Expo's cloud, so this machine needs no Android SDK. It produces a
download link; open it on the phone and install it like any other APK. You
will have to allow "install from unknown sources" once, which Android prompts
for by itself.

**Run the login in an ordinary terminal window, not through me.** It asks for
your email and password at the keyboard, which is interactive, and which
nobody else should be handling anyway.

**From the app's own folder.** This is a workspace, and eas reads the
`eas.json` and `app.config.ts` that sit beside each other:

    cd C:\Users\PC\documents\rx3000\mobile\apps\rx5000
    npx eas-cli login          # a free Expo account; make one if you have none

The project is already linked. `app.config.ts` names it under
`extra.eas.projectId`, written into the repository on purpose so a checkout on
another machine builds the same project without anybody remembering to run
`eas init`.

Then the build:

    npx eas-cli build --profile preview --platform android

It takes roughly ten to fifteen minutes and ends with a URL.

`preview` points at the live API at `rx3000-api.onrender.com`, which now
serves the app's own endpoints, so the APK works on mobile data anywhere with
no firewall rule and no Wi-Fi. This was not true when this file was first
written and the warning that used to be here is gone.

The live API sleeps when nothing has called it for a while, so the first
launch after a quiet spell can take some seconds to answer. That is the
hosting and not the app.

---

## 3. A `lan` APK, against the development API

Only when you need a real binary reading local data. It is the same command
with a different profile:

    npx eas-cli build --profile lan --platform android

**Check the address in `eas.json` before you spend the build on it.** The
`lan` profile has this machine's address written into it, a router hands out a
different one whenever it feels like it, and a wrong address is fifteen
minutes for an APK that cannot reach anything. It has already happened once:
the profile said `192.168.1.105` and the machine had become `192.168.1.101`.

    ipconfig                   # read the IPv4 address
    # then edit the lan profile in apps/rx5000/eas.json to match

As of this writing the profile says `192.168.1.101`.

A phone running a `lan` build also needs the firewall rule below, and needs to
be on the same Wi-Fi.

---

## The development API

Skip this entirely unless you are pointing a handset at this machine, which
means a `lan` build or Expo Go with `EXPO_PUBLIC_API_URL` set.

Windows blocks the phone from reaching the API until a rule lets it through.
This changes a security setting, so **run it yourself**, in an
**Administrator** PowerShell:

    New-NetFirewallRule -DisplayName "RX5000 dev API" -Direction Inbound `
      -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private

`-Profile Private` matters: it opens the port on your home or office Wi-Fi and
not on a public network.

To take it away again afterwards:

    Remove-NetFirewallRule -DisplayName "RX5000 dev API"

**Check it worked** by opening `http://192.168.1.101:8000/api/health` in the
phone's own browser. You want `{"status":"ok"}` or similar. If that page does
not load, nothing else will either, and the problem is the firewall or the
Wi-Fi rather than the app.

To point Expo Go at it, give the address to the dev server rather than
building anything:

    EXPO_PUBLIC_API_URL=http://192.168.1.101:8000 npm start

Note the machine's own address rather than `localhost`: a phone's localhost is
the phone.

---

## After the first install, fixes do not need another APK

The JavaScript comes down over the air on launch and is applied on the next
one, so a fix to a screen, a colour or the scanner's counting reaches an
installed handset without building or sending anything. `README.md` explains
when a new binary is genuinely needed, which is roughly only when the native
shell changes.
