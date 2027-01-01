import { useRef } from 'react';

/** ⓘ in the top bar: how a new person gets going. The same advice as docs/family-guide.md. */
export default function HelpButton() {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button type="button" className="icon-button" onClick={() => dialog.current?.showModal()}
        aria-label="Getting started" title="Getting started">ⓘ</button>
      {/* A click on the backdrop closes it: the dialog itself has no padding. */}
      <dialog ref={dialog} className="help" aria-labelledby="help-title"
        onClick={e => { if (e.target === e.currentTarget) e.currentTarget.close(); }}>
        <div>
          <h2 id="help-title">Getting started</h2>
          <h3>New here?</h3>
          <ul>
            <li>Tap <b>Sign in</b>, then <b>Sign up</b>, and enter your name, email and a password.</li>
            <li>A password needs at least 8 characters, with a capital letter, a small letter, a number and a symbol.</li>
            <li>Open the confirmation link sent to your email within 30 minutes, then come back to this page.</li>
            <li>Forgot your password? Use <b>Forgot username or password?</b> on the sign-in page.</li>
          </ul>
          <h3>Asking questions</h3>
          <ul>
            <li>Type your question in the box and press Enter. <b>■</b> stops an answer.</li>
            <li>Start a <b>New chat</b> for each new topic.</li>
            <li>Check the source links for anything important, such as money or health.</li>
            <li>Use 👍 or 👎 to say whether an answer helped.</li>
          </ul>
          <h3>Documents and photos</h3>
          <ul>
            <li>Tap <b>＋</b> in the message box to add one, then ask about it.</li>
            <li><b>Everyone who signs in can see what you add</b>, so don't upload anything private.</li>
          </ul>
          <h3>Deleted something by mistake?</h3>
          <p>Open <b>🗑 Deleted</b> in the side menu and tap <b>↩ Restore</b> within 30 days.</p>
          <p className="muted">Still stuck? Ask the person who looks after this chat.</p>
          <button type="button" className="button" onClick={() => dialog.current?.close()}>Close</button>
        </div>
      </dialog>
    </>
  );
}
