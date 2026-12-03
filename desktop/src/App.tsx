import { HashRouter, Route, Routes } from "react-router";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Layout } from "./components/Layout";
import { ConfirmProvider } from "./components/Confirm";
import { useTauriEvents } from "./hooks";
import { Overview } from "./pages/Overview";
import { Requirements } from "./pages/Requirements";
import { Install } from "./pages/Install";
import { Database } from "./pages/Database";
import { Settings } from "./pages/Settings";
import { Team } from "./pages/Team";
import { Service } from "./pages/Service";
import { Datasets } from "./pages/Datasets";
import { CommandLine } from "./pages/CommandLine";
import { Runner } from "./pages/Runner";

const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 5_000 } } });

function Routed() {
  useTauriEvents();
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="requirements" element={<Requirements />} />
        <Route path="install" element={<Install />} />
        <Route path="database" element={<Database />} />
        <Route path="settings" element={<Settings />} />
        <Route path="team" element={<Team />} />
        <Route path="service" element={<Service />} />
        <Route path="datasets" element={<Datasets />} />
        <Route path="cli" element={<CommandLine />} />
        <Route path="runner" element={<Runner />} />
        <Route path="*" element={<Overview />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ConfirmProvider>
        <HashRouter><Routed /></HashRouter>
      </ConfirmProvider>
    </QueryClientProvider>
  );
}
