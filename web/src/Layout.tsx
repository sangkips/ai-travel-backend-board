import { Link, NavLink, Outlet } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { NewReviewNotice } from "@/live/NewReviewNotice";
import { NotificationsLink } from "@/reviews/NotificationsPage";

// Add a Place always starts a new one, even from its own page (where the link replaces the history entry).
const NEW_PLACE = { newPlace: true };

/** A main link: highlighted on its own page. */
function MainLink({
  to,
  children,
  end,
  state,
}: {
  to: string;
  children: React.ReactNode;
  end?: boolean;
  state?: object;
}) {
  return (
    <NavLink
      to={to}
      state={state}
      end={end}
      className={({ isActive }) =>
        `flex-1 rounded-md px-1 py-2 text-center text-xs whitespace-nowrap sm:text-sm md:flex-none md:px-3 md:py-1.5 ${
          isActive
            ? "bg-forest-100 font-medium text-forest-900 md:bg-forest-700 md:text-white"
            : "text-forest-900 md:text-white/85 md:hover:text-white"
        }`
      }
    >
      {children}
    </NavLink>
  );
}

export function Layout() {
  const { me, notice, hasToken, problem, signOut } = useAuth();
  return (
    <div className="flex min-h-screen flex-col pb-16 md:pb-0">
      <header className="bg-forest-900 text-white">
        <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3">
          <Link to="/" className="flex items-center gap-2 font-serif text-xl font-semibold">
            <Shield />
            SafeTrail
          </Link>
          {/* On phones the main links are tabs along the bottom of the screen. */}
          <nav
            aria-label="Main"
            className="fixed inset-x-0 bottom-0 z-20 flex gap-1 border-t border-line bg-card px-2 py-2 md:static md:ml-auto md:border-0 md:bg-transparent md:p-0"
          >
            <MainLink to="/" end>
              Explore
            </MainLink>
            <MainLink to="/places/new" state={NEW_PLACE}>
              Add a Place
            </MainLink>
            {me && <MainLink to="/my-reviews">My Reviews</MainLink>}
            {me?.isModerator && <MainLink to="/moderation">Moderation</MainLink>}
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm md:ml-0">
            {me ? (
              <>
                <NotificationsLink />
                <span className="hidden sm:inline">{me.name}</span>
                {me.isModerator && (
                  <span className="hidden rounded bg-lime px-2 py-0.5 text-xs font-medium text-forest-950 sm:inline">
                    Moderator
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => signOut()}
                  className="rounded-md border border-white/30 px-3 py-1 hover:bg-white/10"
                >
                  Sign out
                </button>
              </>
            ) : hasToken ? null : ( // a stored token's `me` is loading or couldn't be checked
              <>
                <Link to="/sign-up" className="text-white/85 hover:text-white">
                  Sign up
                </Link>
                <Link to="/sign-in" className="rounded-md bg-lime px-3 py-1 font-medium text-forest-950">
                  Sign in
                </Link>
              </>
            )}
          </div>
        </div>
      </header>
      {(notice ?? problem) && (
        <p role="status" className="bg-caution-50 px-4 py-2 text-sm text-ink">
          {notice ?? problem}
        </p>
      )}
      <NewReviewNotice />
      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        <Outlet />
      </main>
      <footer className="mx-auto hidden w-full max-w-6xl justify-between border-t border-line px-4 py-4 text-xs text-muted md:flex">
        <span>SafeTrail</span>
        <span>Know before you go.</span>
      </footer>
    </div>
  );
}

function Shield() {
  return (
    <span aria-hidden="true" className="grid size-7 place-items-center rounded-md bg-lime text-forest-950">
      <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth="2">
        <path d="M12 3l7 3v5c0 4.5-3 8.3-7 10-4-1.7-7-5.5-7-10V6l7-3z" />
        <path d="M9 12l2 2 4-4" />
      </svg>
    </span>
  );
}
