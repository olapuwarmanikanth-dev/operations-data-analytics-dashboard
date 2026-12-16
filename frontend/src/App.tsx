import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import Metrics from "./pages/Metrics";
import Orders from "./pages/Orders";
import Overview from "./pages/Overview";
import Quality from "./pages/Quality";

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Overview />} />
        <Route path="orders" element={<Orders />} />
        <Route path="quality" element={<Quality />} />
        <Route path="metrics" element={<Metrics />} />
        <Route path="*" element={<p>Page not found.</p>} />
      </Route>
    </Routes>
  );
}
