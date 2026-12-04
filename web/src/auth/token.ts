/** The signed-in user's access token (valid 7 days, no refresh), kept in localStorage. */
const KEY = "safetrail.token";

function stored(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null; // storage blocked (private mode): signed out
  }
}

/** The token as of now: what requests send. Kept in memory too, so it works when storage is blocked. */
let current: string | null = stored();

export function readToken(): string | null {
  return current;
}

export function writeToken(token: string | null): void {
  current = token;
  try {
    if (token) localStorage.setItem(KEY, token);
    else localStorage.removeItem(KEY);
  } catch {
    // storage blocked: the session lasts until the page closes
  }
}

/** Re-read the token from storage (tests set it directly before rendering the app). */
export function reloadToken(): void {
  current = stored();
}
