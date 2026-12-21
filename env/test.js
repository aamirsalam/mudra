// Firebase web config for the TEST environment (Firebase project "Mudra Test", id mudra-925e7).
// These values are not secret: access is controlled by Google sign-in + firestore.rules (allowlist).
window.MUDRA_ENV = {
  name: 'test',
  firebase: {
    apiKey: 'AIzaSyAFKP0X2Fd5qhpzt0Esq5_1WMAQXqPcenE',
    authDomain: 'mudra-925e7.firebaseapp.com',
    projectId: 'mudra-925e7',
    storageBucket: 'mudra-925e7.firebasestorage.app',
    messagingSenderId: '298172207311',
    appId: '1:298172207311:web:944d96b33cf29dfd5a67ba'
  },
  // App Check (reCAPTCHA Enterprise site key for this project's web app). Leave as REPLACE_ME to keep it off.
  // Setup steps: docs/PROD-SETUP.md, Part J.
  appCheck: { siteKey: 'REPLACE_ME' }
};
