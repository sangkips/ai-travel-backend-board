import { useMutation, useQuery } from "@apollo/client/react";
import { useState } from "react";
import { Link } from "react-router";
import { useAuth } from "@/auth/AuthProvider";
import { errorMessage } from "@/errors";
import { graphql } from "@/gql";
import type { NotificationsQuery } from "@/gql/graphql";
import { REVIEWER_ROLE_TEXT } from "@/places/labels";

export const NotificationsDocument = graphql(`
  query Notifications {
    notifications(limit: 50) {
      id
      kind
      reason
      placeId
      placeName
      reviewerRole
      isRead
      createdAt
    }
  }
`);

const MarkNotificationReadDocument = graphql(`
  mutation MarkNotificationRead($notificationId: UUID!) {
    markNotificationRead(notificationId: $notificationId)
  }
`);

type Notification = NotificationsQuery["notifications"][number];

/** What happened to your Reviews and the Places you discovered, newest first. */
export function NotificationsPage() {
  const { me, hasToken } = useAuth();
  // A stored token whose `me` is loading or couldn't be checked (the header says why): not signed out.
  if (!me && hasToken) return null;
  if (!me) {
    return (
      <p className="mx-auto max-w-sm">
        <Link to="/sign-in" className="underline">
          Sign in to see your notifications
        </Link>
      </p>
    );
  }
  return <Notifications />;
}

function Notifications() {
  // Moderation decides later: opening the page asks again (the header's count shares this result).
  const { data, error } = useQuery(NotificationsDocument, { fetchPolicy: "cache-and-network" });
  const notifications = data?.notifications ?? [];
  return (
    <section className="mx-auto flex max-w-2xl flex-col gap-2">
      <h1 className="text-xl font-semibold">Notifications</h1>
      {error && (
        <p role="alert" className="rounded bg-red-50 px-3 py-2 text-red-800">
          {errorMessage(error)}
        </p>
      )}
      {data && notifications.length === 0 && <p className="text-sm text-slate-600">Nothing yet.</p>}
      <ul aria-label="Notifications" className="flex flex-col gap-2">
        {notifications.map((notification) => (
          <li
            key={notification.id}
            className={`rounded border px-3 py-2 text-sm ${notification.isRead ? "text-slate-600" : "font-medium"}`}
          >
            <Message notification={notification} />
            {!notification.isRead && <MarkRead id={notification.id} />}
          </li>
        ))}
      </ul>
    </section>
  );
}

function Message({ notification }: { notification: Notification }) {
  const place = (
    <Link to={`/places/${notification.placeId}`} className="underline">
      {notification.placeName ?? "a Place"}
    </Link>
  );
  switch (notification.kind) {
    case "REVIEW_ON_YOUR_PLACE": {
      const role = notification.reviewerRole;
      return (
        <p>
          {role ? `A ${REVIEWER_ROLE_TEXT[role]}` : "Someone"} reviewed {place}
        </p>
      );
    }
    case "REVIEW_REJECTED":
      return (
        <p>
          Your Review of {place} was Rejected: {notification.reason ?? "it broke the rules"}
        </p>
      );
    case "PHOTO_REJECTED":
      return (
        <p>
          A Photo on your Review of {place} was Rejected: {notification.reason ?? "it broke the rules"}
        </p>
      );
  }
}

function MarkRead({ id }: { id: string }) {
  const [error, setError] = useState<string | null>(null);
  const [markRead, { loading }] = useMutation(MarkNotificationReadDocument, {
    variables: { notificationId: id },
    // The API answers only whether it was marked: mark the cached one too.
    update(cache, { data }) {
      if (!data?.markNotificationRead) return;
      cache.modify({
        id: cache.identify({ __typename: "GQLNotification", id }),
        fields: { isRead: () => true },
      });
    },
  });

  async function mark() {
    setError(null);
    try {
      await markRead();
    } catch (failure) {
      setError(errorMessage(failure));
    }
  }

  return (
    <div className="mt-1 flex items-center gap-2">
      <button
        type="button"
        disabled={loading}
        onClick={() => void mark()}
        className="rounded border px-2 py-0.5 text-xs font-normal"
      >
        Mark as read
      </button>
      {error && (
        <span role="alert" className="text-xs text-red-800">
          {error}
        </span>
      )}
    </div>
  );
}

/** The header's link here, with how many of the latest notifications are unread (shares this page's query). */
export function NotificationsLink() {
  const { data } = useQuery(NotificationsDocument);
  const unread = data?.notifications.filter((n) => !n.isRead).length ?? 0;
  return <Link to="/notifications">{unread > 0 ? `Notifications (${unread} unread)` : "Notifications"}</Link>;
}
