import { WorkspaceScopePicker } from "../components/WorkspaceScopePicker";

interface WorkspaceScopeProps {
  onGenerated: () => void;
}

export function WorkspaceScope({ onGenerated }: WorkspaceScopeProps) {
  return (
    <div className="workspace-scope-pane">
      <h1 className="settings-heading">Choose workspace folders</h1>
      <WorkspaceScopePicker
        mode="startup"
        title="Which code folders belong on your map?"
        intro="Choose a suggested parent folder or paste its path, then select Inspect Folder. Check the folders to include. Generate Map saves this selection and builds your workspace map."
        generateLabel="Generate Map"
        autoInspectSavedProfile
        restoreSavedSelection
        onGenerated={onGenerated}
      />
    </div>
  );
}
