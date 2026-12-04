import { lazy, StrictMode, Suspense, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import "./styles.css";

const HarborAtlas = lazy(() => import("./example/HarborAtlas"));
const App = lazy(() => import("./App"));

function subscribeRoute(notify: () => void) {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
}

function Entry() {
  const route = useSyncExternalStore(subscribeRoute, () => window.location.hash);
  const example = !route || route === "#explore";
  return <Suspense fallback={<p role="status" className="tab-loading">Opening Graphify…</p>}>
    {example ? <HarborAtlas/> : <App key={route}/>}
  </Suspense>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Entry />
  </StrictMode>,
);
