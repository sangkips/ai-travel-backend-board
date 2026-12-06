import { Navigate, RouterProvider, type RouteObject, type createBrowserRouter } from "react-router";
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
import { ActivityPage } from "@/reviews/ActivityPage";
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
      { path: "activity", element: <ActivityPage /> },
      // Older links: My Reviews and Notifications are tabs of Your activity now.
      { path: "my-reviews", element: <Navigate to="/activity?tab=reviews" replace /> },
      { path: "moderation", element: <ModerationPage /> },
      { path: "reviews/:reviewId/report", element: <ReportPage kind="Review" /> },
      { path: "photos/:photoId/report", element: <ReportPage kind="Photo" /> },
      { path: "notifications", element: <Navigate to="/activity?tab=notifications" replace /> },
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
