import { RouterProvider, type RouteObject, type createBrowserRouter } from "react-router";
import { AuthProvider } from "@/auth/AuthProvider";
import { SignInPage } from "@/auth/SignInPage";
import { SignUpPage } from "@/auth/SignUpPage";
import { Layout } from "@/Layout";

export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { index: true, element: <p>The map arrives in W2.</p> },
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
