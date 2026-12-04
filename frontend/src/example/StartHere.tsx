import { HarborOrbit } from "./HarborOrbit";
import "./harbor.css";

export default function StartHere() {
  return <main className="harbor-atlas guide-start"><div className="guide-intro">
    <div className="guide-story">
      <div className="ha-kicker">Fictional workspace / North Pier</div>
      <h1>Which departure time can the crew trust?</h1>
      <p>The timetable says <strong>07:40</strong>. The kiosk still says <strong>07:10</strong>. Graphify connects the approval, the two repositories and the release so you can see where they diverged.</p>
      <a className="guide-primary" href="#explore">Open the 3D map <span aria-hidden="true">→</span></a>
      <ol className="guide-steps">
        <li><a href="#explore">Map</a><p>Choose <strong>Follow the plan</strong> to trace the change. Select a line to see the two sources behind it.</p></li>
        <li><a href="#harbor-search">Search</a><p>Choose <strong>Decisions</strong> to find the departure approval, or <strong>Recommendations</strong> to see what still needs a decision.</p></li>
      </ol>
    </div>
    <HarborOrbit selected="plan" edge={null} onNode={id => { window.location.hash = "explore/" + id; }}
      onEdge={edge => { window.location.hash = "explore/" + edge.source + "/" + edge.target; }}/>
    <div className="guide-own"><strong>Use your own workspace</strong><a href="#search">Search saved records</a><a href="#documents">Find a document</a><a href="#changes">Review scan changes</a></div>
  </div></main>;
}
