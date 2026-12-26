import { lazy, ReactNode, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AuthProvider, useAuth } from "./lib/auth";
import { PrefsProvider } from "./lib/prefs";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import { LoginPage, RegisterPage } from "./pages/Auth";

const Dashboard = lazy(() => import("./pages/Dashboard"));
const Accounts = lazy(() => import("./pages/Accounts"));
const AccountDetail = lazy(() => import("./pages/AccountDetail"));
const AssetDetail = lazy(() => import("./pages/AssetDetail"));
const Transactions = lazy(() => import("./pages/Transactions"));
const Performance = lazy(() => import("./pages/Performance"));
const Analysis = lazy(() => import("./pages/Analysis"));
const Income = lazy(() => import("./pages/Income"));
const Calendar = lazy(() => import("./pages/Calendar"));
const Tax = lazy(() => import("./pages/Tax"));
const Planning = lazy(() => import("./pages/Planning"));
const Budget = lazy(() => import("./pages/Budget"));
const Imports = lazy(() => import("./pages/Imports"));
const Integrations = lazy(() => import("./pages/Integrations"));
const Alerts = lazy(() => import("./pages/Alerts"));
const Market = lazy(() => import("./pages/Market"));
const Documents = lazy(() => import("./pages/Documents"));
const Settings = lazy(() => import("./pages/Settings"));
const Assistant = lazy(() => import("./pages/Assistant"));

function Protected({ children }: { children: ReactNode }) {
  const { user, ready } = useAuth();
  const loc = useLocation();
  if (!ready) return <Loading />;
  if (!user) return <Navigate to="/login" replace state={{ from: loc.pathname + loc.search }} />;
  return (
    <Layout>
      <Suspense fallback={<Loading />}>{children}</Suspense>
    </Layout>
  );
}

export default function App() {
  return (
    <PrefsProvider>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route path="/" element={<Protected><Dashboard /></Protected>} />
            <Route path="/accounts" element={<Protected><Accounts /></Protected>} />
            <Route path="/accounts/:id" element={<Protected><AccountDetail /></Protected>} />
            <Route path="/assets/:id" element={<Protected><AssetDetail /></Protected>} />
            <Route path="/transactions" element={<Protected><Transactions /></Protected>} />
            <Route path="/performance" element={<Protected><Performance /></Protected>} />
            <Route path="/analysis" element={<Protected><Analysis /></Protected>} />
            <Route path="/income" element={<Protected><Income /></Protected>} />
            <Route path="/calendar" element={<Protected><Calendar /></Protected>} />
            <Route path="/tax" element={<Protected><Tax /></Protected>} />
            <Route path="/planning" element={<Protected><Planning /></Protected>} />
            <Route path="/budget" element={<Protected><Budget /></Protected>} />
            <Route path="/imports" element={<Protected><Imports /></Protected>} />
            <Route path="/integrations" element={<Protected><Integrations /></Protected>} />
            <Route path="/alerts" element={<Protected><Alerts /></Protected>} />
            <Route path="/market" element={<Protected><Market /></Protected>} />
            <Route path="/documents" element={<Protected><Documents /></Protected>} />
            <Route path="/settings" element={<Protected><Settings /></Protected>} />
            <Route path="/assistant" element={<Protected><Assistant /></Protected>} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </PrefsProvider>
  );
}
