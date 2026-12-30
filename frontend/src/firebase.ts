import { initializeApp } from 'firebase/app';
import { getAuth, type Auth } from 'firebase/auth';

function connect(): Auth | null {
  try {
    return getAuth(initializeApp({
      apiKey: import.meta.env.VITE_FIREBASE_API_KEY,
      authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN,
      projectId: import.meta.env.VITE_FIREBASE_PROJECT_ID,
    }));
  } catch (error) {
    // The sample manual works without accounts.
    console.error('Firebase could not start:', error);
    return null;
  }
}

export const auth = connect();
