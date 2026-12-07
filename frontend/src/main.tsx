import { lazy, StrictMode, Suspense, useSyncExternalStore } from "react";
import { createRoot } from "react-dom/client";
import { GuideNav } from "./components/GuideNav";
import { personalWorkspace } from "./config";
import "./tokens.css";
import "./styles.css";
import "./ui.css";

const HarborAtlas = lazy(() => import("./example/HarborAtlas"));
const StartHere = lazy(() => import("./example/StartHere"));
const RecordSearch = lazy(() => import("./components/RecordSearch"));
const App = lazy(() => import("./App"));
const WorkspaceHome = lazy(() => import("./components/WorkspaceHome"));

function subscribeRoute(notify: () => void) {
  window.addEventListener("hashchange", notify);
  return () => window.removeEventListener("hashchange", notify);
}

function Entry() {
  const route = useSyncExternalStore(subscribeRoute, () => window.location.hash);
  const [page, source, target] = route.slice(1).split("/");
  const start = !page || page === "start";
  const personal = (start && personalWorkspace) || page === "evidence";
  const example = start || page === "explore" || page === "harbor-search";
  return <Suspense fallback={<p role="status" className="tab-loading">Opening Graphify…</p>}>
    {personal ? <>
      <GuideNav page={start ? "start" : "map"}/>
      <WorkspaceHome overview={start}/>
    </> : example ? <>
      <GuideNav page={start ? "start" : page === "explore" ? "map" : "search"} example={!start}/>
      {start ? <StartHere/> : page === "explore" ?
        <main><HarborAtlas key={route} initial={source} target={target}/></main> :
        <main><RecordSearch example/></main>}
    </> : <App route={page}/>}
  </Suspense>;
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Entry />
  </StrictMode>,
);
