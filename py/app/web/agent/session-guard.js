/** Client navigation gate. Backend ownership checks remain the security boundary. */
export class SessionGuard {
  #phase = 'checking';
  #revision = 0;
  get authenticated() { return this.#phase === 'authenticated'; }
  get phase() { return this.#phase; }
  checking() {
    this.#phase = 'checking';
    return ++this.#revision;
  }
  accept(revision) {
    if (revision !== this.#revision) return false;
    this.#phase = 'authenticated';
    return true;
  }
  guest() {
    ++this.#revision;
    this.#phase = 'guest';
  }
}

export function syncAuthRoute(authenticated) {
  // The Android host supplies the session after WebView initialization.
  if (document.body.classList.contains('embedded') || location.hash === '#app') return;
  const path = authenticated ? '/agent/ui' : '/agent/login';
  if (location.pathname !== path) history.replaceState(null, '', path);
}

export function readWebEntry(search) {
  const query = new URLSearchParams(search);
  if (query.get('next') === 'references') return {page: 'references', referenceId: null, compose: false};
  const value = query.get('reference') || '';
  const id = /^[1-9]\d*$/.test(value) ? Number(value) : 0;
  const referenceId = Number.isSafeInteger(id) && id > 0 ? id : null;
  return {page: 'agent', referenceId, compose: Boolean(referenceId) && query.get('intent') === 'compose'};
}
