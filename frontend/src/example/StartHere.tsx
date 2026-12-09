import { HarborOrbit } from "./HarborOrbit";
import { useHarborLayers } from "./useHarborLayers";
import "./harbor.css";

export default function StartHere() {
  const layers = useHarborLayers();
  return <main className="harbor-atlas guide-start"><div className="guide-intro">
    <section className="guide-story" aria-labelledby="workspace-title">
      <div className="ha-kicker">My workspace</div>
      <h1 id="workspace-title">Choose what to map</h1>
      <p>Start with a local code folder. Graphify shows how the work inside it connects.</p>
      <a className="guide-primary" href="#scope">Choose workspace folders <span aria-hidden="true">→</span></a>
      <ol className="guide-steps">
        <li><strong>Select folders</strong><p>Pick a parent folder and choose <b>Inspect Folder</b>. Check the folders you want, then choose <b>Generate Map</b>.</p></li>
        <li><a href="#map">Open my map</a><p>Already have a map? Open it and select a group to inspect its connections.</p></li>
        <li><a href="#search">Search my workspace</a><p>Find a file, function, heading or document by name.</p></li>
      </ol>
    </section>
    <section className="guide-example" aria-labelledby="example-title">
      <div className="ha-kicker">Fictional workspace</div>
      <h2 id="example-title">The North Pier timetable</h2>
      <p>Why does the kiosk still say <strong>07:10</strong> after the move to <strong>07:40</strong>? Hide a source group to narrow the map, or select a connection to see its evidence.</p>
      <HarborOrbit layers={layers} selected={null} edge={null} onNode={id => { window.location.hash = "explore/" + id; }}
        onEdge={edge => { window.location.hash = "explore/" + edge.source + "/" + edge.target; }}/>
      <div className="guide-example-actions"><a href="#explore">Explore the example map →</a><a href="#harbor-search">Search example records</a></div>
    </section>
    <div className="guide-own"><strong>Document folders</strong><a href="#first-project">Set up a document folder</a><a href="#documents">Find a document</a><a href="#changes">Review scan changes</a></div>
  </div></main>;
}
