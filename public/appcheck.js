// Firebase App Check (reCAPTCHA Enterprise): proves a request comes from this site, so a script holding the
// public Firebase config can't hammer Firestore and use up the free daily quota. It stays off until a site key
// is set in env/*.js (appCheck.siteKey), and only blocks anything once it is enforced in the Firebase console.
import {initializeAppCheck,ReCaptchaEnterpriseProvider} from 'https://www.gstatic.com/firebasejs/10.14.1/firebase-app-check.js';

// The site key from env/*.js, or null while it is missing or still REPLACE_ME (App Check then stays off).
export const siteKey = env => {
  const k = env && env.appCheck && env.appCheck.siteKey;
  return typeof k === 'string' && k && !/^REPLACE/.test(k) ? k : null;
};

// Starts App Check once per Firebase app.
const started = new WeakMap();
export function startAppCheck(app, key) {
  if (!key) return null;
  if (!started.has(app)) started.set(app, initializeAppCheck(app, { provider: new ReCaptchaEnterpriseProvider(key), isTokenAutoRefreshEnabled: true }));
  return started.get(app);
}
