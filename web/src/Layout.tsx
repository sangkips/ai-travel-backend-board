import { Link, Outlet } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { NewReviewNotice } from "@/live/NewReviewNotice";
import { NotificationsLink } from "@/reviews/NotificationsPage";

export function Layout() {
  const { me, notice, hasToken, problem, signOut } = useAuth();
  return (
    <div className="min-h-screen bg-white text-slate-900">
      <header className="flex items-center justify-between border-b px-4 py-3">
        <Link to="/" className="font-semibold">
          SafeTrail
        </Link>
        <nav className="flex items-center gap-3 text-sm">
          {me ? (
            <>
              <Link to="/my-reviews">My Reviews</Link>
              {me.isModerator && <Link to="/moderation">Moderation</Link>}
              <NotificationsLink />
              <span>{me.name}</span>
              {me.isModerator && (
                <span className="rounded bg-indigo-100 px-2 py-0.5 text-xs font-medium text-indigo-900">Moderator</span>
              )}
              <button type="button" onClick={() => signOut()} className="rounded border px-3 py-1">
                Sign out
              </button>
            </>
          ) : hasToken ? null : ( // a stored token's `me` is loading or couldn't be checked
            <>
              <Link to="/sign-in">Sign in</Link>
              <Link to="/sign-up">Sign up</Link>
            </>
          )}
        </nav>
      </header>
      {(notice ?? problem) && (
        <p role="status" className="bg-amber-50 px-4 py-2 text-sm text-amber-900">
          {notice ?? problem}
        </p>
      )}
      <NewReviewNotice />
      <main className="p-4">
        <Outlet />
      </main>
    </div>
  );
}
