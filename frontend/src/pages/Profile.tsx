/** Your account, and, if you administer this pharmacy, the pharmacy itself.
 *
 *  The two are on one page but kept visibly apart, because they carry different
 *  authority. Anyone may rename themselves or change their own password. The
 *  company details print on receipts and statutory returns, so only an
 *  administrator may edit them; everyone else sees them read-only, which is
 *  useful in its own right when you are covering an unfamiliar branch.
 *
 *  Whether the fields are editable is answered by the server, not inferred from
 *  the role string here. A permission the client decides is a permission the
 *  client can be wrong about.
 */
import { FormEvent, useEffect, useState } from "react";
import { Buildings, FloppyDisk, Image as ImageIcon, Key, Password, PencilSimple, Printer, Trash, UserCircle } from "@phosphor-icons/react";
import { api, errorText  } from "../api";
import { printDocument } from "../document";
import { forgetLetterhead, letterhead } from "../letterhead";
import { useToast } from "../components/Toast";
import { Block } from "../components/Skeleton";
import PinInput from "../components/PinInput";
import Blobatar, { choicesFor, defaultSeed } from "../components/Blobatar";
import { useSession } from "../session";
import PageHead from "../components/PageHead";
import InfoHint from "../components/InfoHint";

interface Me {
  id: number; username: string; full_name: string;
  role: string; active: boolean; can_edit_company: boolean;
  avatar_seed?: string;
}
interface CompanyField { key: string; label: string; value: string }

export default function Profile() {
  const [me, setMe] = useState<Me | null>(null);
  const [name, setName] = useState("");
  /** The face they have chosen, or are choosing. Saved with the name, because
   *  they are the same act: this is who I am on every screen. */
  const [seed, setSeed] = useState("");
  const session = useSession();
  const [fields, setFields] = useState<CompanyField[] | null>(null);
  const [editable, setEditable] = useState(false);
  const [savingName, setSavingName] = useState(false);
  const [savingCompany, setSavingCompany] = useState(false);
  const [logo, setLogo] = useState<string | null>(null);
  const [logoBusy, setLogoBusy] = useState(false);
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm: "" });
  const [newPin, setNewPin] = useState("");
  /** The code being replaced. A change costs the code, not just the password:
   *  while the password alone was enough, anybody who learned one could take
   *  over the attribution the PIN exists to provide. */
  const [currentPin, setCurrentPin] = useState("");
  const [confirmPin, setConfirmPin] = useState("");
  const [pinPassword, setPinPassword] = useState("");
  const [pinBusy, setPinBusy] = useState(false);
  const [pinState, setPinState] = useState<{ pin_set: boolean } | null>(null);
  /** The shop this person is standing in, and where it is.
   *
   *  Said on this page because of a real misreading: the company profile below
   *  carries the business's street, somebody read it as their own branch's,
   *  and concluded the system was mixing the branches up. It was not - it had
   *  simply never said which address was whose.
   */
  const [here, setHere] = useState<{ branch: string; address: string[] } | null>(null);

  useEffect(() => {
    api.get<{ pin_set: boolean }>("/api/auth/pin").then(setPinState).catch(() => undefined);
  }, []);

  async function changePin(e: FormEvent) {
    e.preventDefault();
    if (newPin.length !== 4) { toast.error("A PIN is four digits."); return; }
    if (newPin !== confirmPin) { toast.error("The two PINs do not match."); return; }
    // Said here rather than after a round trip: the server refuses it either
    // way, and a form that could have known is a form that wasted the wait.
    if (pinState?.pin_set && currentPin.length !== 4) {
      toast.error("Enter the PIN you have now, to change it."); return;
    }
    if (pinState?.pin_set && currentPin === newPin) {
      toast.error("That is the PIN you already have."); return;
    }
    setPinBusy(true);
    try {
      await api.post("/api/auth/pin", {
        pin: newPin, password: pinPassword,
        ...(pinState?.pin_set ? { current_pin: currentPin } : {}),
      });
      // The same two acts, said the same way as the button that started them.
      toast.ok(pinState?.pin_set
        ? "Your till PIN is replaced."
        : "Your till PIN is created. It is yours and nobody else can read it.");
      setNewPin(""); setConfirmPin(""); setPinPassword(""); setCurrentPin("");
      setPinState({ pin_set: true });
    } catch (err) {
      toast.error(errorText(err, "That PIN could not be set."));
      setCurrentPin("");
    } finally {
      setPinBusy(false);
    }
  }
  const toast = useToast();

  useEffect(() => {
    api.get<Me>("/api/profile/me")
      .then((m) => { setMe(m); setName(m.full_name); setSeed(m.avatar_seed ?? ""); })
      .catch((e) => toast.error(errorText(e)));
    api.get<{ fields: CompanyField[]; editable: boolean }>("/api/profile/company")
      .then((c) => { setFields(c.fields); setEditable(c.editable); })
      .catch((e) => toast.error(errorText(e)));
    api.get<{ logo?: string; branch?: string; address?: string[] }>(
      "/api/profile/company/letterhead")
      .then((h) => {
        setLogo(h.logo || "");
        setHere({ branch: h.branch || "", address: h.address || [] });
      })
      .catch(() => setLogo(""));
  }, []);

  async function saveName(e: FormEvent) {
    e.preventDefault();
    setSavingName(true);
    try {
      const r = await api.put<{ message: string; avatar_seed: string }>(
        "/api/profile/me", { full_name: name, avatar_seed: seed });
      toast.ok(r.message);
      // The corner of the screen wears this face too, so it has to change
      // with it rather than at the next sign-in.
      session.refresh?.();
    } catch (e: any) {
      toast.error(errorText(e));
    } finally {
      setSavingName(false);
    }
  }

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    // Caught here rather than at the server: the two boxes disagreeing is a
    // typing slip, and a round trip to be told so is a round trip wasted.
    if (pw.new_password !== pw.confirm) {
      toast.error("The two new passwords do not match.");
      return;
    }
    try {
      const r = await api.post<{ message: string }>("/api/profile/password", {
        current_password: pw.current_password,
        new_password: pw.new_password,
      });
      toast.ok(r.message);
      setPw({ current_password: "", new_password: "", confirm: "" });
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }

  /** Put the pharmacy's mark on everything it prints.
   *
   *  Read back as a data URI rather than trusted from the file the browser
   *  holds: what the server stored is what will print, and showing the local
   *  copy instead is how a preview and a document come to differ.
   */
  async function uploadLogo(file: File) {
    setLogoBusy(true);
    try {
      const form = new FormData();
      form.append("file", file);
      const r = await api.post<{ message: string }>("/api/profile/company/logo", form);
      forgetLetterhead();
      const head = await letterhead();
      setLogo(head.logo || "");
      toast.ok(r.message);
    } catch (e) {
      toast.error(errorText(e, "That logo could not be uploaded."));
    } finally {
      setLogoBusy(false);
    }
  }

  async function removeLogo() {
    setLogoBusy(true);
    try {
      const r = await api.delete<{ message: string }>("/api/profile/company/logo");
      forgetLetterhead();
      setLogo("");
      toast.ok(r.message);
    } catch (e) {
      toast.error(errorText(e, "That logo could not be removed."));
    } finally {
      setLogoBusy(false);
    }
  }

  /** What a document will actually look like, with today's branding on it.
   *
   *  Guessing from a logo thumbnail whether a letterhead is right is how a
   *  pharmacy discovers its address is missing on the fiftieth statement. The
   *  sample carries invented figures and says so.
   */
  async function previewDocument() {
    forgetLetterhead();
    const head = await letterhead();
    printDocument(head, {
      kind: "Sample document",
      to: ["Example Wholesalers (Pvt) Ltd", "12 Samora Machel Avenue", "Harare"],
      meta: [
        { label: "Account", value: "CR0001" },
        { label: "Date", value: new Date().toLocaleDateString() },
        { label: "Amount due", value: "1,240.00", strong: true },
      ],
      columns: [
        { key: "date", label: "Date", width: "22mm" },
        { key: "reference", label: "Reference", width: "30mm" },
        { key: "description", label: "Description" },
        { key: "debit", label: "Debit", numeric: true, width: "24mm" },
        { key: "credit", label: "Credit", numeric: true, width: "24mm" },
        { key: "balance", label: "Balance", numeric: true, width: "26mm" },
      ],
      opening: { description: "Balance brought forward", balance: "820.00" },
      rows: [
        { date: "01/06", reference: "INV-1042", description: "Invoice",
          debit: "620.00", credit: "", balance: "1,440.00" },
        { date: "14/06", reference: "EFT-8891", description: "Payment. Thank you",
          debit: "", credit: "200.00", balance: "1,240.00" },
      ],
      totals: { description: "Closing balance", debit: "620.00",
                credit: "200.00", balance: "1,240.00" },
      ageing: [
        { label: "90 days", value: "0.00" }, { label: "60 days", value: "0.00" },
        { label: "30 days", value: "820.00" }, { label: "Current", value: "420.00" },
        { label: "Amount due", value: "1,240.00", strong: true },
      ],
      note: "These figures are invented. This page is here to show how the "
          + "branding, address and bank details will sit on a real document.",
    });
  }

  async function saveCompany(e: FormEvent) {
    e.preventDefault();
    if (!fields) return;
    setSavingCompany(true);
    try {
      const values = Object.fromEntries(fields.map((f) => [f.key, f.value]));
      const r = await api.put<{ message: string }>("/api/profile/company", { values });
      toast.ok(r.message);
    } catch (e: any) {
      toast.error(errorText(e));
    } finally {
      setSavingCompany(false);
    }
  }

  return (
    <div className="page">
      {/* Static: known before any request, so it never waits. */}
      <PageHead title="Profile" sub="Your account and the pharmacy you are signed in to." />

      <section className="card">
        <h3 className="card-title"><UserCircle size={18} /> Your details</h3>
        <form className="stack" onSubmit={saveName}>
          <div className="field-row">
            <label>
              Full name
              <input value={name} onChange={(e) => setName(e.target.value)} required />
            </label>
            <label>
              Username
              {/* Not editable: it is the identity every audit row is written
                  against, and renaming it would orphan that history. */}
              <input value={me?.username ?? ""} readOnly disabled />
            </label>
            <label>
              Role
              <input value={me?.role ?? ""} readOnly disabled style={{ textTransform: "capitalize" }} />
            </label>
          </div>
          {/* THE FACE, CHOSEN RATHER THAN UPLOADED.
              A pharmacy is not a social network and nobody is putting a
              photograph of themselves on a till, but a staff list of identical
              discs is unreadable and a dispensing history where every row wears
              the same initial names nobody. These are drawn from a string, so
              picking one costs a file that does not exist, an upload that does
              not happen and a moderation decision nobody has to make.

              Everyone already has one before they come here: the first is drawn
              from their own name, so a new account looks finished on the first
              sign-in rather than after a visit to this page. */}
          <div className="field-row av-current">
            <Blobatar seed={seed} name={me?.full_name} id={me?.id} size={56} />
            <div>
              <b>Your face on every screen</b>
              <div className="muted small">
                In the corner, on the staff list, and beside what you dispensed.
                Pick one, then save.
              </div>
            </div>
          </div>
          <div className="av-grid">
            {choicesFor(me?.full_name, me?.id).map((option) => {
              // The first of the list is what they get with nothing saved, so
              // choosing it means "the one I already had" rather than a blank.
              const mine = (seed || defaultSeed(me?.full_name, me?.id)) === option;
              return (
                <button key={option} type="button"
                        className={`av-pick${mine ? " is-on" : ""}`}
                        aria-pressed={mine}
                        aria-label={mine ? "Your current face" : "Use this face"}
                        onClick={() => setSeed(option)}>
                  <Blobatar seed={option} size={44} />
                </button>
              );
            })}
          </div>

          <div>
            <button className="btn primary" disabled={savingName || !me}>
              <FloppyDisk size={16} /> {savingName ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <h3 className="card-title"><Key size={18} /> Password
          <InfoHint>
            At least 8 characters. You must enter the current password,
            otherwise an unattended till would be a password reset for anyone
            who walked up to it.
          </InfoHint>
        </h3>
        <form className="stack" onSubmit={changePassword}>
          <div className="field-row">
            <label>
              Current password
              <input type="password" autoComplete="current-password" required
                value={pw.current_password}
                onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            </label>
            <label>
              New password
              <input type="password" autoComplete="new-password" required minLength={8}
                value={pw.new_password}
                onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
            </label>
            <label>
              Repeat new password
              <input type="password" autoComplete="new-password" required minLength={8}
                value={pw.confirm}
                onChange={(e) => setPw({ ...pw, confirm: e.target.value })} />
            </label>
          </div>
          <div><button className="btn secondary"><PencilSimple size={14} weight="bold" /> Change password</button></div>
        </form>
      </section>

      <section className="card">
        <h3 className="card-title"><Password size={18} /> Till PIN
          <InfoHint>
            Four digits, for the authorisation prompts and for unlocking a
            till that has gone quiet. It never signs you in: the password
            starts a session, the PIN says who is standing at a machine that
            is already signed in. On a shared counter that is the only honest
            way to record who did what.
          </InfoHint>
        </h3>
        <form className="stack" onSubmit={changePin}>
          <div className="pin-setup">
            {/* Replacing a code costs the code. The password on its own used to
                be enough, which meant anybody who learned a password could take
                over the attribution that the whole feature exists to provide. */}
            {pinState?.pin_set && (
              <label className="lock-field">
                Current PIN
                <PinInput value={currentPin} onChange={setCurrentPin}
                          autoFocus={false} />
              </label>
            )}
            <label className="lock-field">
              {pinState?.pin_set ? "New PIN" : "Choose a PIN"}
              <PinInput value={newPin} onChange={setNewPin} autoFocus={false} />
            </label>
            <label className="lock-field">
              Repeat it
              <PinInput value={confirmPin} onChange={setConfirmPin} autoFocus={false} />
            </label>
            <label className="lock-field">
              Your password
              <input
                type="password" autoComplete="current-password"
                value={pinPassword}
                onChange={(e) => setPinPassword(e.target.value)}
              />
            </label>
          </div>
          <p className="muted small">
            {pinState?.pin_set
              ? "Changing it asks for the one you have now, as well as your password. "
                + "If you have forgotten it, an administrator can clear it and you "
                + "then set a new one yourself."
              : "No PIN is set yet, so the till will not lock and the authorisation prompts ask for your password."}
            {" "}Nobody else can set your PIN, not even an administrator: a code
            somebody else chose records the wrong person against an action.
          </p>
          <div>
            {/* CREATE, OR REPLACE. Never the same word for both.
                "Replace PIN" offered to somebody who has never had one names
                an act they cannot perform and asks them to find a code they
                do not have. The condition was already here and already right
                - `pin_set` is `bool(user.pin_hash)` on the server - but the
                first-time label said "Set PIN", which reads as a setting
                being adjusted rather than a code being made for the first
                time. The two halves of this button are two different acts and
                now say so. */}
            <button className="btn secondary" disabled={pinBusy}>
              {pinBusy
                ? "Saving…"
                : pinState?.pin_set ? "Replace PIN" : "Create PIN"}
            </button>
          </div>
        </form>
      </section>

      <section className="card">
        <h3 className="card-title"><Buildings size={18} /> Company profile</h3>
        {/* WHOSE ADDRESS THIS IS. The fields below belong to the business and
            print on statutory returns; the shop somebody actually stands in
            has its own street, its own telephone and its own council
            registration, kept under Branches. Without this line the two are
            indistinguishable on the screen, and the one that is wrong for you
            is the one you are reading. */}
        {here?.branch && (
          <p className="hint">
            These are the business's details. You are working at{" "}
            <b>{here.branch}</b>
            {here.address.length
              ? <>, at {here.address.join(", ")}</>
              : <>, and nobody has recorded that shop's address yet</>}
            {" "}— that is what prints on what you sell and dispense, not the
            street below. A branch's own details are changed under Branches.
          </p>
        )}
        {!editable && fields && (
          <p className="alert warn">
            These details print on receipts and statutory returns, so only an
            administrator can change them. You can read them here.
          </p>
        )}
        <form className="stack" onSubmit={saveCompany}>
          <div className="field-grid">
            {fields
              ? fields.map((f, i) => (
                  <label key={f.key}>
                    {f.label}
                    <input
                      value={f.value}
                      disabled={!editable}
                      onChange={(e) => {
                        const next = [...fields];
                        next[i] = { ...f, value: e.target.value };
                        setFields(next);
                      }}
                    />
                  </label>
                ))
              // The labels are not known until the server names them, so these
              // ghost. The heading above does not.
              : Array.from({ length: 8 }).map((_, i) => (
                  <label key={i}>
                    <Block w="14ch" h={11} />
                    <Block h={38} round="md" />
                  </label>
                ))}
          </div>
          {editable && (
            <div>
              <button className="btn primary" disabled={savingCompany || !fields}>
                <FloppyDisk size={16} /> {savingCompany ? "Saving…" : "Save company profile"}
              </button>
            </div>
          )}
        </form>
      </section>

      {/* Branding. Separate from the company profile because it is not a field
          you type, and because the only way to know it is right is to look at
          a document, which is what the preview is for. */}
      <section className="card">
        <h3 className="card-title"><ImageIcon size={18} /> Brand
          <InfoHint>
            The mark and the details above print on every statement,
            remittance, claim schedule and report this pharmacy produces.
          </InfoHint>
        </h3>

        <div className="brand-row">
          <div className="brand-mark">
            {logo === null
              ? <Block h={90} round="md" />
              : logo
                ? <img src={logo} alt="The pharmacy's logo" />
                : <div className="brand-empty">
                    <ImageIcon size={22} />
                    <span>No logo yet</span>
                  </div>}
          </div>

          <div className="brand-actions">
            {editable ? (
              <>
                <label className="btn secondary" style={{ cursor: "pointer" }}>
                  <ImageIcon size={15} /> {logo ? "Replace logo" : "Upload logo"}
                  <input
                    type="file"
                    accept="image/png,image/jpeg,image/svg+xml,image/webp"
                    style={{ display: "none" }}
                    disabled={logoBusy}
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      // Cleared so choosing the same file twice still fires.
                      e.target.value = "";
                      if (f) uploadLogo(f);
                    }}
                  />
                </label>
                {logo && (
                  <button className="btn secondary" onClick={removeLogo}
                          disabled={logoBusy}>
                    <Trash size={15} /> Remove
                  </button>
                )}
              </>
            ) : (
              <span className="muted small">
                Only an administrator can change the branding.
              </span>
            )}
            <button className="btn secondary" onClick={previewDocument}
                  aria-label="Preview a printed document" title="Preview a printed document">
              <Printer size={15} />
            </button>
            <span className="muted small">
              PNG, JPEG, SVG or WebP, under 512KB. It prints about two
              centimetres wide, so a wordmark reads better than a photograph.
            </span>
          </div>
        </div>
      </section>
    </div>
  );
}
