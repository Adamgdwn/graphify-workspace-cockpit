# Graphify Workspace Cockpit · Document search and evidence maps

Someone maintaining several repositories may know the name of a plan and still need to find the release or source file it refers to. In the cockpit, search the plan's name, open its 3D map, and select a connection to read the evidence behind it. The browser can then open the document using the reader's existing Microsoft access. Search runs locally and the map loads on demand. Neither step requires a language model.

## What a reviewer can try

| Action | What to look for |
| --- | --- |
| In **Documents**, search for a filename or folder. | Results come from this machine's saved metadata listing. Each result has a root label and relative path. The search also reports when the listing was made. |
| Choose **View in 3D map**. | The selected document is in focus. Drag to rotate, or use **Inspect evidence** with the keyboard. Select a point to read its connections, then choose a connected item's name to inspect it. **Search results** returns to the original list. |
| Compare two kinds of connection. | A recorded reference can cite a release note. An overlap can flag similar work for review. A proposed connection describes planned work, and an older-copy connection can point to an earlier revision. A contributor supplies the evidence and status. |
| Choose **Open document in OneDrive**. | For a listed `.docx` in a configured personal OneDrive for Business library, the link targets Word for the web. Microsoft handles sign-in and access. Other supported library views can display the file differently. |
| Try a listed document with no recorded trail. | The inspector shows just the document. It can still offer an open link if the library is configured. A referenced document absent from the listing has no document link. |

The 3D map answers “how does this document connect to that work?” For a code-level question, the agent lookup tools can search across indexed repositories and trace links within a repository through the CLI, HTTP or MCP. The **Working Copies** table under **Findings** answers “which copy needs review?” It compares copies for source differences, local Git work and likely Python release packaging, and can flag older files and folders. Those flags support a human decision about what to keep.

## How the repository fits together

| Repository location | Responsibility |
| --- | --- |
| `frontend/src/tabs/Documents.tsx` | Plain search, search results and navigation into a document's map. |
| `frontend/src/components/DocumentEvidence.tsx` | Interactive 3D view, keyboard picker, relationship details and open links. |
| `backend/routes/graph_query.py` | Read-only HTTP entry points for search and the document evidence map. |
| `backend/services/business_documents.py` | Builds and searches the SQLite listing from explicitly configured metadata roots. |
| `backend/services/document_evidence.py` | Reads the optional catalog, checks document handles against the local listing and resolves links. |
| `tests/test_business_documents.py` | Fictional fixtures that exercise search, linked and missing documents, library types and API access. |
| `launcher/`, `scripts/`, `.github/workflows/` | Native startup, developer commands and continuous integration. |

## Public code and private configuration

The portable identifier is a root label plus a relative path, such as `demo:Plans/Harbor Service Plan.docx`. Each machine maps the label to its own local sync or mount folder. A shared catalog can then describe the same relationship on both machines despite different filesystem paths.

GitHub can carry the code, schema, fictional fixtures and test instructions. Each installation keeps its folder configuration, document listing, real library addresses and evidence catalog in its private state directory. The default is the git-ignored `workspace/state/`. After moving or renaming a file, refresh the listing and update affected catalog references. Opening a link uses existing access permissions.

## Reproduce the review

Run the following command from a feature-enabled checkout with the backend dependencies installed.

```console
python -m pytest -q tests/test_business_documents.py
```

The tests create temporary files for a fictional proposal and budget and exercise both personal and team-library link formats. They run without a Microsoft account.

### Test in a browser

1. In private state, add an approved folder to `working-copy-roots.json` with its absolute path, a stable label and mode `metadata`. In `document-evidence.json`, use the same label for the library and record a trail. The README's **Document evidence maps** section shows the catalog format.
2. From the repository root, with the backend environment active, run `python -m backend.lookup documents scan --verify`. Check the reported result before using the new listing.
3. On Windows, start `launcher\launch-cockpit.bat`. On macOS, with Node and npm on the terminal's path, run `bash scripts/start.sh` and keep the terminal open. Open `http://localhost:5173/#documents`, search the name, inspect a recorded connection and open the document. Seeing the expected title and first section in the signed-in browser completes the check.

In the Windows and macOS installation rehearsal, a fictional plan exercised search, rotation, evidence selection, return navigation and the exact outgoing link. The test intercepted the fictional web address locally. The separate signed-in preview check opened a real Word document on both platforms.
