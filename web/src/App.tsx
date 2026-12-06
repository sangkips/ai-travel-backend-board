import { RouterProvider, type RouteObject, type createBrowserRouter } from "react-router";
import { AuthProvider } from "@/auth/AuthProvider";
import { SignInPage } from "@/auth/SignInPage";
import { SignUpPage } from "@/auth/SignUpPage";
import { Layout } from "@/Layout";
import { ModerationPage } from "@/moderation/ModerationPage";
import { ReportPage } from "@/moderation/Report";
import { AddPlacePage } from "@/places/AddPlacePage";
import { BoundaryPage } from "@/places/BoundaryPage";
import { MapPage } from "@/places/MapPage";
import { PlacePage } from "@/places/PlacePage";
import { MyReviewsPage } from "@/reviews/MyReviewsPage";
import { NotificationsPage } from "@/reviews/NotificationsPage";
import { WriteReviewPage } from "@/reviews/WriteReviewPage";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <MapPage /> },
      { path: "places/new", element: <AddPlacePage /> },
      { path: "places/:placeId", element: <PlacePage /> },
      { path: "places/:placeId/boundary", element: <BoundaryPage /> },
      { path: "places/:placeId/review", element: <WriteReviewPage /> },
      { path: "my-reviews", element: <MyReviewsPage /> },
      { path: "moderation", element: <ModerationPage /> },
      { path: "reviews/:reviewId/report", element: <ReportPage kind="Review" /> },
      { path: "photos/:photoId/report", element: <ReportPage kind="Photo" /> },
      { path: "notifications", element: <NotificationsPage /> },
      { path: "sign-in", element: <SignInPage /> },
      { path: "sign-up", element: <SignUpPage /> },
    ],
  },
];

export function App({ router }: { router: ReturnType<typeof createBrowserRouter> }) {
  return (
    <AuthProvider>
      <RouterProvider router={router} />
    </AuthProvider>
  );
}
