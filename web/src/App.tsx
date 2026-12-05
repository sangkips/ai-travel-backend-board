import { RouterProvider, type RouteObject, type createBrowserRouter } from "react-router";
import { AuthProvider } from "@/auth/AuthProvider";
import { SignInPage } from "@/auth/SignInPage";
import { SignUpPage } from "@/auth/SignUpPage";
import { Layout } from "@/Layout";
import { AddPlacePage } from "@/places/AddPlacePage";
import { MapPage } from "@/places/MapPage";
import { PlacePage } from "@/places/PlacePage";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <MapPage /> },
      { path: "places/new", element: <AddPlacePage /> },
      { path: "places/:placeId", element: <PlacePage /> },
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
