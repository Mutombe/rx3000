# Getting it onto a phone

Two ways. The first works in about two minutes and needs no account; the
second gives you a real `.apk` you can send to anybody.

Both talk to the development API on this machine, at
`http://192.168.1.105:8000`, so **the phone has to be on the same Wi-Fi**.
Nothing is published and nothing touches the live system.

---

## One thing to do first, whichever way you go

Windows blocks the phone from reaching the API until a rule lets it through.
This changes a security setting, so run it yourself, in an **Administrator**
PowerShell:

    New-NetFirewallRule -DisplayName "RX5000 dev API" -Direction Inbound `
      -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private

`-Profile Private` matters: it opens the port on your home or office Wi-Fi and
not on a public network.

To take it away again afterwards:

    Remove-NetFirewallRule -DisplayName "RX5000 dev API"

**Check it worked** by opening `http://192.168.1.105:8000/api/health` in the
phone's browser. You want `{"status":"ok"}` or similar. If that page does not
load, nothing else below will either, and the problem is the firewall or the
Wi-Fi rather than the app.

---

## 1. Right now, with Expo Go

Install **Expo Go** from the Play Store, then on this machine:

    cd mobile
    npm run patient        # or: npm run staff

A QR code appears in the terminal. Scan it with Expo Go and the app opens.
Edit a file and it reloads on the phone while you are holding it, which is
what makes this the one to test with.

**What does not work in Expo Go:** push notifications. Android stopped
allowing remote push inside Expo Go, so adding a pharmacy will say
notifications are unavailable rather than asking permission. Everything else
behaves: signing in, the texted code, finding your pharmacy, your record, the
driver's round and the map.

---

## 2. A real APK you can install and keep

Built in Expo's cloud, so this machine needs no Android SDK. It produces a
download link; open it on the phone and install it like any other APK. You
will have to allow "install from unknown sources" once, which Android prompts
for by itself.

**You have to sign in first**, because it builds under your account and
nobody else should be handling your password:

    cd mobile
    npx eas-cli login          # a free Expo account; make one if you have none
    npx eas-cli init           # once, to create the project

Then the build:

    npx eas-cli build --profile lan --platform android

`lan` is the profile that points at this machine. There is also `preview`,
which points at the live API at `rx3000-api.onrender.com` and therefore works
anywhere on mobile data — but only once the patient app's endpoints have
actually been deployed there, which at the time of writing they have not.

The build takes roughly ten to fifteen minutes and ends with a URL.

### If the machine's address changes

`192.168.1.105` is this machine's address on the current Wi-Fi, and a router
may hand out a different one tomorrow. Check with `ipconfig`, then change the
`lan` profile in `eas.json` and build again. Expo Go has no such problem: it
works out the address every time it starts, which is another reason to test
with it and keep the APK for showing people.
