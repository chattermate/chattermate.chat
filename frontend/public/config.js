// Runtime configuration - this file gets replaced at container startup
// (docker-entrypoint.sh) with values from VITE_* env vars.
// Assigned to `self` so the service worker can importScripts() it too;
// in a page self === window, so window.APP_CONFIG still works.
// Defaults are EMPTY so the app's resolution chain in src/config/api.ts
// applies: APP_CONFIG -> import.meta.env.VITE_* (dev .env / build env) ->
// same-origin. Never localhost:8000, so a self-hosted deployment that
// doesn't set the VITE_* env vars talks to its own domain.
self.APP_CONFIG = {
  // API URLs
  API_URL: "",
  WS_URL: "",
  WIDGET_URL: "",
  
  // Firebase Configuration
  FIREBASE_API_KEY: "",
  FIREBASE_AUTH_DOMAIN: "",
  FIREBASE_PROJECT_ID: "",
  FIREBASE_MESSAGING_SENDER_ID: "680125690355",
  FIREBASE_APP_ID: "",
  FIREBASE_STORAGE_BUCKET: "",
  FIREBASE_MEASUREMENT_ID: "",
  FIREBASE_VAPID_KEY: "",
  
  // Razorpay Checkout
  RAZORPAY_KEY_ID: "rzp_test_T92OR9gqPBht0N",
  GTM_ID: "",

  // Google Fonts API
  GOOGLE_FONTS_API_KEY: "",
  
  // Node Environment
  NODE_ENV: "development",
  HOST: "0.0.0.0"
}; 