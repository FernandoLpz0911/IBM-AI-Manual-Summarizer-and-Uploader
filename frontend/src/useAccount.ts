import { useEffect, useState } from 'react';
import { onAuthStateChanged } from 'firebase/auth';
import { auth } from './firebase';

export interface Account {
  id: string;
  email: string;
}

/** The signed-in account. `checking` is true until Firebase knows, so a refresh keeps you in. */
export function useAccount() {
  const [account, setAccount] = useState<Account | null>(null);
  const [checking, setChecking] = useState(auth !== null);

  useEffect(() => {
    if (!auth) return;
    return onAuthStateChanged(auth, (user) => {
      setChecking(false);
      setAccount(user && { id: user.uid, email: user.email ?? '' });
    });
  }, []);

  return { account, checking };
}
