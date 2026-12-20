// Firebase web config for the PROD environment (Firebase project "Mudra", id mudra-academy).
// These values are not secret: access is controlled by Google sign-in + firestore.rules (allowlist).
window.MUDRA_ENV = {
  name: 'prod',
  firebase: {
    apiKey: 'AIzaSyAbVLJJT-0zDdf78W2XAXrdhydnotZ0bt0',
    authDomain: 'mudra-academy.firebaseapp.com',
    projectId: 'mudra-academy',
    storageBucket: 'mudra-academy.firebasestorage.app',
    messagingSenderId: '719648476492',
    appId: '1:719648476492:web:152a371ed3246600f413e9'
  },
  // App Check (reCAPTCHA Enterprise site key for this project's web app). Leave as REPLACE_ME to keep it off.
  // Setup steps: docs/PROD-SETUP.md, Part J.
  appCheck: { siteKey: 'REPLACE_ME' }
};
